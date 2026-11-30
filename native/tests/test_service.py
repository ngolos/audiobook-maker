import asyncio
import io
import re
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile

from native.web import create_app
from native.store import Store, BusyError
from native.worker import Worker
from native.core import chapter_filename

BASE = "/apps/audiobook/"

class ServiceTests(unittest.TestCase):
    def test_unicode_filenames_fit_linux_limit(self):
        self.assertLessEqual(len(chapter_filename(1,'Chapter 1 — '+'😀'*85).encode('utf-8')),255)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.app = create_app({"TESTING": True, "DATA_DIR": self.root,
                               "SECRET_KEY": "test-signing-secret", "SESSION_COOKIE_SECURE": False})
        self.a = self.app.test_client()
        self.b = self.app.test_client()
        self.store = self.app.extensions["store"]

    def token(self, client):
        response = client.get(BASE)
        self.assertEqual(response.status_code, 200)
        return re.search(r'name="csrf-token" content="([^"]+)"', response.text)[1]

    def upload(self, text="ГЛАВА 1\nПервая глава.\nГЛАВА 2\nВторая глава.", client=None, filename="book.txt"):
        client = client or self.a
        token = self.token(client)
        r = client.post(BASE+"api/jobs", headers={"X-CSRF-Token":token}, data={
            "file": (io.BytesIO(text.encode()), filename), "voice":"ru-RU-SvetlanaNeural",
            "rate":"0", "mode":"chapters", "clean":"true"})
        self.assertEqual(r.status_code, 201, r.text)
        return r.json["id"], token

    def test_csrf_and_visitor_isolation(self):
        r = self.a.post(BASE+"api/jobs", data={"file":(io.BytesIO(b"hello"),"x.txt")})
        self.assertEqual(r.status_code, 403)
        job, token = self.upload()
        self.token(self.b)
        self.assertEqual(self.b.get(BASE+"api/jobs/"+job).status_code, 404)
        self.assertEqual(self.b.get(BASE+f"api/jobs/{job}/files/book.zip").status_code, 404)
        self.assertEqual(self.b.get(BASE+"api/jobs").json["jobs"], [])
        self.assertEqual(self.a.get(BASE+"api/jobs/"+job).status_code, 200)

    def test_bad_extensions_and_invalid_utf8_do_not_crash_worker(self):
        token = self.token(self.a)
        bad = self.a.post(BASE+"api/jobs", headers={"X-CSRF-Token":token}, data={
            "file":(io.BytesIO(b"bad"),"bad.html"),"voice":"ru-RU-SvetlanaNeural"})
        self.assertEqual(bad.status_code, 400)
        job, _ = self.upload(text="", filename="empty.txt")
        Worker(self.store).run_once()
        result = self.a.get(BASE+"api/jobs/"+job).json
        self.assertEqual(result["state"], "error")
        self.assertIn("text", result["error"].lower())
        r=self.a.post(BASE+'api/jobs',headers={'X-CSRF-Token':token},data={'file':(io.BytesIO(b'\xff\xfe\x80'),'bad.txt')})
        self.assertEqual(r.status_code,201)
        Worker(self.store).run_once()
        self.assertIn('UTF-8',self.store.get(r.json['id'])['error'])

    def test_public_queue_limits_and_selection_validation(self):
        job,token=self.upload()
        Worker(self.store).run_once()
        response=self.a.post(BASE+f'api/jobs/{job}/start',headers={'X-CSRF-Token':token},json={'selected':[-1]})
        self.assertEqual(response.status_code,400)
        self.upload(); self.upload()
        response=self.a.post(BASE+'api/jobs',headers={'X-CSRF-Token':token},data={'file':(io.BytesIO(b'text'),'fourth.txt')})
        self.assertEqual(response.status_code,409)

    def test_other_worker_recovery_does_not_release_cancellation(self):
        job,token=self.upload()
        self.store.claim('prepare'); self.store.cancel(job)
        self.store.recover('convert')
        self.assertEqual(self.store.get(job)['state'],'cancelling')
        self.store.recover('prepare')
        self.assertEqual(self.store.get(job)['state'],'cancelled')

    def test_durable_resume_keeps_completed_audio_and_builds_valid_zip(self):
        job, token = self.upload()
        worker = Worker(self.store)
        self.assertTrue(worker.run_once())
        prepared = self.a.get(BASE+"api/jobs/"+job).json
        self.assertEqual(prepared["state"], "review")
        self.assertEqual(len(prepared["chapters"]), 2)
        r = self.a.post(BASE+f"api/jobs/{job}/start", headers={"X-CSRF-Token":token}, json={"selected":[0,1]})
        self.assertEqual(r.status_code, 200)
        sample = self.root/"sample.mp3"
        subprocess.run(["ffmpeg","-v","error","-f","lavfi","-i","anullsrc=r=24000:cl=mono",
                        "-t","0.1","-b:a","48k",str(sample)],check=True)
        calls = []
        fail = [True]
        async def synth(text, voice, rate, destination, cancelled):
            calls.append(text)
            if "Вторая" in text and fail[0]:
                destination.write_bytes(b"truncated")
                raise ConnectionError("temporary failure")
            destination.write_bytes(sample.read_bytes())
        worker = Worker(self.store, synthesize=synth, attempts=1)
        worker.run_once()
        failed = self.a.get(BASE+"api/jobs/"+job).json
        self.assertEqual(failed["state"], "error")
        self.assertEqual(sum(bool(c["file"]) for c in failed["chapters"]), 1)
        fail[0] = False
        # Reopen the database and worker to simulate a process restart.
        restarted = Store(self.root)
        self.a.post(BASE+f"api/jobs/{job}/start", headers={"X-CSRF-Token":token}, json={})
        Worker(restarted, synthesize=synth, attempts=1).run_once()
        ready = self.a.get(BASE+"api/jobs/"+job).json
        self.assertEqual(ready["state"], "complete", ready)
        self.assertEqual(sum("Первая" in t for t in calls), 1)
        downloaded = self.a.get(BASE+f"api/jobs/{job}/files/book.zip")
        self.assertEqual(downloaded.status_code, 200)
        with ZipFile(io.BytesIO(downloaded.data)) as z:
            self.assertEqual(len(z.namelist()), 2)
            self.assertTrue(all(z.read(n).startswith(b"ID3") or len(z.read(n))>100 for n in z.namelist()))
        downloaded.close()

    def test_restart_reclaims_work_and_cancel_delete_are_coordinated(self):
        job, token = self.upload()
        row = self.store.claim("prepare")
        self.assertEqual(row["id"], job)
        self.store.recover("prepare")
        self.assertEqual(self.store.get(job)["state"], "uploaded")
        self.store.claim("prepare")
        self.a.post(BASE+f"api/jobs/{job}/cancel", headers={"X-CSRF-Token":token})
        self.assertEqual(self.a.delete(BASE+"api/jobs/"+job, headers={"X-CSRF-Token":token}).status_code,409)
        self.store.set_state(job,"cancelled")
        self.assertEqual(self.a.delete(BASE+"api/jobs/"+job, headers={"X-CSRF-Token":token}).status_code,200)
        self.assertIsNone(self.store.get(job))


if __name__ == "__main__":
    unittest.main()
