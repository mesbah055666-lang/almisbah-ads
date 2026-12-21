"""Live progress for the app (adapted from ركن هادئ). Best-effort checkpoints from the single serialized work job.

Only progress counters leave the runner. Never stage files, change HEAD, or
write a success result here: the workflow still has to save its data.
"""
import json
import os
import subprocess
import threading
import time

from . import store

REF = 'refs/heads/misbah-progress'
FORMAT = 'misbah-progress-1'


def _git(*args, data=None):
    return subprocess.run(['git', *args], cwd=store.ROOT, input=data, text=True,
                          capture_output=True, check=True, timeout=10).stdout.strip()


class Channel:
    """Append tiny snapshots to a dedicated branch with the checkout's normal git permissions."""
    def __init__(self):
        self.parent = None

    def __call__(self, snapshot):
        if self.parent is None:
            if _git('ls-remote', '--heads', 'origin', REF):
                # Use a private ref. The media worktree needs its own FETCH_HEAD.
                ref = 'refs/misbah/checkpoint-' + snapshot['run']
                _git('fetch', '--quiet', '--no-write-fetch-head', '--no-tags', '--depth=1',
                     'origin', REF + ':' + ref)
                parent = _git('rev-parse', ref)
                if (_git('ls-tree', '--name-only', parent) != 'current.json' or
                        json.loads(_git('show', parent + ':current.json')).get('format') != FORMAT):
                    raise ValueError('unrelated branch')
                self.parent = parent
            else:
                self.parent = ''
        blob = _git('hash-object', '-w', '--stdin', data=json.dumps(snapshot, separators=(',', ':')))
        tree = _git('mktree', data='100644 blob ' + blob + '\tcurrent.json\n')
        parent = ['-p', self.parent] if self.parent else []
        commit = _git('commit-tree', tree, *parent, '-m', 'misbah: progress [skip ci]')
        # No force: an unexpected concurrent writer must not lose its data.
        _git('push', '--quiet', 'origin', commit + ':' + REF)
        self.parent = commit


class Reporter:
    def __init__(self, run, attempt, send):
        self.state = dict(format=FORMAT, run=run, attempt=attempt, steps=[])
        self.send = send
        self.lock = threading.Condition()
        self.changed = self.closed = False
        self.worker = threading.Thread(target=self._publish, daemon=True)
        self.worker.start()

    def update(self, key, done=0, total=0, partial=False):
        with self.lock:
            if self.closed:
                return
            steps = self.state['steps']
            now, stamp = time.monotonic(), int(time.time())
            if not steps or steps[-1]['key'] != key:
                steps.append(dict(key=key, at=stamp))
                self.samples = []
            if partial:
                steps[-1]['partial'] = True
            if 0 <= done <= total and total:
                row = steps[-1]
                row.update(done=done, total=total)
                # Exclude probe frames. Smooth recent throughput, including slow scenes.
                # Blender quality is adaptive, so its progress uses timeline units.
                if key in ('draw',):
                    samples = self.samples
                    if not samples or now - samples[-1][0] >= 5:
                        samples.append((now, done))
                        while len(samples) > 2 and now - samples[1][0] > 120:
                            samples.pop(0)
                    row.pop('eta', None)
                    dt, count = now - samples[0][0], done - samples[0][1]
                    if (len(samples) >= 3 and dt >= 20 and count >= 8 and done < total
                            and done > samples[-2][1]):
                        row['eta'] = round(dt * (total - done) / count)
            self.state['updated'] = stamp
            self.changed = True
            self.lock.notify()

    def close(self, failed):
        with self.lock:
            self.state['failed'] = failed
            self.closed = self.changed = True
            self.lock.notify()
        self.worker.join(timeout=3)

    def _publish(self):
        last, sent, errors = -1000, 0, 0
        while True:
            with self.lock:
                self.lock.wait_for(lambda: self.changed)
                steps = self.state['steps']
                wait = last + (6 if len(steps) != sent else 30) - time.monotonic()
                if wait > 0 and not self.closed:
                    self.lock.wait(timeout=wait)
                    continue
                closing, sent = self.closed, len(steps)
                snap = dict(self.state, steps=[dict(row) for row in steps])
                self.changed = False
            try:
                self.send(snap)
                errors = 0
            except Exception as exc:
                errors += 1
                print('progress unavailable:', type(exc).__name__, flush=True)
                if errors >= 2:
                    return
            if closing:
                return
            last = time.monotonic()


_active = None


def start():
    global _active
    run = os.environ.get('GITHUB_RUN_ID', '')
    if os.environ.get('GITHUB_ACTIONS') == 'true' and run.isdigit():
        try:
            _active = Reporter(run, int(os.environ.get('GITHUB_RUN_ATTEMPT', 1)), Channel())
        except Exception:
            _active = None


def phase(key, done=0, total=0, partial=False):
    if _active is not None:
        _active.update(key, done, total, partial)


def stop(failed):
    global _active
    if _active is not None:
        if not failed:
            phase('sync')
        _active.close(failed)
        _active = None
