"""Exit 0 when an earlier run of the same job (same action and target) is still running or waiting, so this one is skipped.
Jobs whose extra text makes each one different (a link or a text ad) are never treated as duplicates."""
import json, os, sys, urllib.request

def main():
    act, aid = os.environ.get('IN_ACTION', ''), os.environ.get('IN_ID', '')
    if act in ('add_url', 'add_text', 'check', ''): return 1
    me, repo, tok = int(os.environ.get('GITHUB_RUN_ID', '0')), os.environ.get('GITHUB_REPOSITORY', ''), os.environ.get('GH_TOKEN', '')
    title = f'{act} {aid}'.strip()
    try:
        req = urllib.request.Request(f'https://api.github.com/repos/{repo}/actions/workflows/misbah.yml/runs?per_page=30',
                                     headers={'Authorization': 'Bearer ' + tok, 'Accept': 'application/vnd.github+json'})
        runs = json.load(urllib.request.urlopen(req, timeout=20)).get('workflow_runs', [])
    except Exception as e:
        print('duplicate check skipped:', e); return 1
    for r in runs:
        if r['id'] < me and r['status'] != 'completed' and r.get('event') == 'workflow_dispatch' and (r.get('display_title') or '').strip() == title:
            print(f'same job already running: run {r["id"]}'); return 0
    return 1

if __name__ == '__main__':
    sys.exit(main())
