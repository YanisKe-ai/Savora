"""Eigenständiger Test für tools/savora_ruecknahme.py (nicht in run_all). Alles in Temp-Ordnern.
Aufruf: python3 tests/test_kv4_ruecknahme.py"""
import json, os, shutil, subprocess, sys, tempfile
HERE = os.path.dirname(os.path.abspath(__file__))
TOOL = os.path.join(os.path.dirname(HERE), 'tools', 'savora_ruecknahme.py')
ENV = dict(os.environ, GIT_AUTHOR_NAME='T', GIT_AUTHOR_EMAIL='t@t', GIT_COMMITTER_NAME='T', GIT_COMMITTER_EMAIL='t@t')
fails = []

def sh(cwd, *a):
    p = subprocess.run(a, cwd=cwd, capture_output=True, text=True, env=ENV)
    if p.returncode: raise RuntimeError(f'{a}: {p.stderr}')
    return p.stdout.strip()
def tool(cwd, *a):
    return subprocess.run([sys.executable, os.path.join(cwd, 'tools', 'savora_ruecknahme.py'), *a], cwd=cwd, capture_output=True, text=True, env=ENV)
def check(name, cond, info=''):
    print(('OK   ' if cond else 'FEHLER ') + name + ('' if cond else f' | {info}'))
    if not cond: fails.append(name)
def w(repo, name, text):
    p = os.path.join(repo, name); os.makedirs(os.path.dirname(p), exist_ok=True); open(p, 'w').write(text)
def r(repo, name): return open(os.path.join(repo, name)).read()
def snap(repo): return (sh(repo, 'git', 'rev-parse', 'HEAD'), sh(repo, 'git', 'status', '--porcelain'), sh(repo, 'git', 'branch', '--list'))

def neues_repo(base, nr):
    repo = os.path.join(base, f'repo{nr}')
    sh(base, 'git', 'init', '-q', '-b', 'main', repo)
    w(repo, 'a.txt', 'a1\na2\na3\n'); w(repo, 'b.txt', 'b1\n'); w(repo, 'andere.txt', 'x\n')
    sh(repo, 'git', 'add', '-A'); sh(repo, 'git', 'commit', '-qm', 'Basis')
    base_sha = sh(repo, 'git', 'rev-parse', 'HEAD')
    w(repo, 'a.txt', 'a1\nLAUF\na3\n'); sh(repo, 'git', 'commit', '-qam', 'Lauf 1'); c1 = sh(repo, 'git', 'rev-parse', 'HEAD')
    w(repo, 'b.txt', 'b1\nb2\n'); sh(repo, 'git', 'commit', '-qam', 'Lauf 2'); c2 = sh(repo, 'git', 'rev-parse', 'HEAD')
    man = {'run_id': 'testlauf', 'beschreibung': 'Test', 'baseline': base_sha, 'commits': [c1, c2],
           'dateien': ['a.txt', 'b.txt'], 'ausgeschlossen': ['tools/'], 'status': 'aktiv'}
    w(repo, 'tools/runs/testlauf.json', json.dumps(man, indent=2))
    os.makedirs(os.path.join(repo, 'tools'), exist_ok=True)
    shutil.copy(TOOL, os.path.join(repo, 'tools', 'savora_ruecknahme.py'))
    sh(repo, 'git', 'add', '-A'); sh(repo, 'git', 'commit', '-qm', 'Werkzeug und Manifest')
    return repo

base = tempfile.mkdtemp(prefix='kv4-ruecknahme-test-')
try:
    # 1 Trockenlauf + Standardmodus ändern nichts; unbeteiligte ungesicherte Datei bleibt
    repo = neues_repo(base, 1)
    w(repo, 'unbeteiligt.txt', 'meine Notiz')
    vorher = snap(repo)
    p = tool(repo, 'testlauf', '--ohne-tests'); check('Trockenlauf Exit 0', p.returncode == 0, p.stdout + p.stderr)
    check('Standard ändert nichts', snap(repo) == vorher)
    p = tool(repo, 'testlauf', '--pruefen', '--ohne-tests')
    check('--pruefen ändert nichts', p.returncode == 0 and snap(repo) == vorher and 'unbeteiligt.txt' in p.stdout, p.stdout)
    check('Temp-Worktrees entfernt', 'kopie' not in sh(repo, 'git', 'worktree', 'list'))

    # 2 Ausführen
    w(repo, 'c.txt', 'spaeter'); sh(repo, 'git', 'add', 'c.txt'); sh(repo, 'git', 'commit', '-qm', 'Spätere unabhängige Änderung')
    vorher = snap(repo)
    p = tool(repo, 'testlauf', '--ausfuehren', '--ohne-tests'); check('Ausführen Exit 0', p.returncode == 0, p.stdout + p.stderr)
    check('Ausgabe nennt PR-Befehl', 'gh pr create' in p.stdout and 'gh pr merge' in p.stdout and '--auto' in p.stdout)
    check('echter Arbeitsbaum/HEAD unverändert', snap(repo)[0] == vorher[0] and snap(repo)[1] == vorher[1])
    check('unbeteiligte Datei erhalten', r(repo, 'unbeteiligt.txt') == 'meine Notiz')
    br = 'ruecknahme-testlauf'
    check('Branch angelegt', br in sh(repo, 'git', 'branch', '--list'))
    check('a.txt zurück', sh(repo, 'git', 'show', f'{br}:a.txt') == 'a1\na2\na3')
    check('b.txt zurück', sh(repo, 'git', 'show', f'{br}:b.txt') == 'b1')
    check('spätere Änderung erhalten', sh(repo, 'git', 'show', f'{br}:c.txt') == 'spaeter')
    log = sh(repo, 'git', 'log', '--format=%s', f'main..{br}').split('\n')
    check('genau 2 Gegen-Commits + Manifest-Commit', len(log) == 3 and all(s.startswith('Rücknahme testlauf:') for s in log), log)
    check('Manifest-Status gesetzt', json.loads(sh(repo, 'git', 'show', f'{br}:tools/runs/testlauf.json'))['status'] == 'zurueckgenommen')
    # Nach Einarbeiten des Branches: zweiter Aufruf idempotent
    sh(repo, 'git', 'stash', '-u', '-q'); sh(repo, 'git', 'merge', '-q', '--no-edit', br); sh(repo, 'git', 'stash', 'pop', '-q')
    vorher = snap(repo)
    p = tool(repo, 'testlauf', '--ausfuehren', '--ohne-tests')
    check('zweiter Aufruf: bereits zurückgenommen', p.returncode == 0 and 'ereits zurückgenommen' in p.stdout and snap(repo) == vorher, p.stdout + p.stderr)

    # 3 Konflikt durch spätere Änderung an denselben Zeilen
    repo = neues_repo(base, 3)
    w(repo, 'a.txt', 'a1\nSPAETER\na3\n'); sh(repo, 'git', 'commit', '-qam', 'Später gleiche Zeile')
    vorher = snap(repo)
    p = tool(repo, 'testlauf', '--ausfuehren', '--ohne-tests')
    check('Konflikt: Exit ≠ 0', p.returncode != 0, p.stdout)
    check('Konflikt nennt Datei', 'a.txt' in p.stderr and 'KONFLIKT' in p.stderr, p.stderr)
    check('Konflikt: nichts geändert, kein Branch', snap(repo) == vorher and 'ruecknahme-testlauf' not in sh(repo, 'git', 'branch', '--list'))
    check('Konflikt: Temp-Worktree weg', len(sh(repo, 'git', 'worktree', 'list').split('\n')) == 1)

    # 4 Ungesicherte Änderung an betroffener Datei stoppt
    repo = neues_repo(base, 4)
    w(repo, 'a.txt', 'lokal geändert\n'); vorher = snap(repo)
    p = tool(repo, 'testlauf', '--ausfuehren', '--ohne-tests')
    check('betroffene ungesicherte Datei stoppt', p.returncode != 0 and 'a.txt' in p.stderr and snap(repo) == vorher and r(repo, 'a.txt') == 'lokal geändert\n', p.stderr)

    # 5 ungültiges Manifest / unbekannte Commits
    p = tool(repo, 'gibtsnicht'); check('fehlendes Manifest: Exit 2', p.returncode == 2, p.stderr)
    m = json.loads(r(repo, 'tools/runs/testlauf.json')); m['commits'] = ['0123456789abcdef0123456789abcdef01234567']
    w(repo, 'tools/runs/kaputt.json', json.dumps(dict(m, run_id='kaputt')))
    p = tool(repo, 'kaputt', '--ohne-tests'); check('unbekannter Commit stoppt', p.returncode == 1 and 'existiert nicht' in p.stderr, p.stderr)
finally:
    shutil.rmtree(base, ignore_errors=True)
print('\nALLE GRÜN' if not fails else f'\n{len(fails)} FEHLER: {fails}')
sys.exit(1 if fails else 0)
