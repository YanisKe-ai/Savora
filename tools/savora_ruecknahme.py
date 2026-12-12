#!/usr/bin/env python3
"""Savora-Rücknahme: nimmt EINEN Arbeitsdurchlauf sicher zurück (nur Standardbibliothek).

Aufruf:
  python3 tools/savora_ruecknahme.py <run_id>                 (= --pruefen, Trockenlauf, ändert nichts)
  python3 tools/savora_ruecknahme.py <run_id> --pruefen
  python3 tools/savora_ruecknahme.py <run_id> --ausfuehren    (legt Branch ruecknahme-<run_id> mit Gegen-Commits an)
  Zusatz: --ohne-tests   (Schnelltests in der Kopie auslassen)

Das Werkzeug fasst den echten Arbeitsbaum NIE an: Probe und Ausführung laufen in einem temporären
git-Worktree ausserhalb des Repos. Kein reset --hard, kein clean, kein Force, kein Push, kein Merge.
Manifest: tools/runs/<run_id>.json (Format: tools/runs/README.md).
Exit-Codes: 0 = in Ordnung / bereits zurückgenommen, 1 = sicherer Stopp (Konflikt, ungesicherte Änderungen,
Tests rot ...), 2 = Aufruf oder Manifest ungültig."""
import json, os, re, shutil, socket, subprocess, sys, tempfile, datetime

STATUS_ERLEDIGT = 'zurueckgenommen'


class Stopp(Exception):
    def __init__(self, msg, code=1):
        super().__init__(msg); self.code = code


def git(cwd, *args, check=True, env=None):
    e = dict(os.environ); e['LC_ALL'] = 'C.UTF-8'
    if env: e.update(env)
    p = subprocess.run(['git', *args], cwd=cwd, capture_output=True, text=True, env=e)
    if check and p.returncode != 0:
        raise Stopp(f'git {" ".join(args)} fehlgeschlagen: {(p.stderr or p.stdout).strip()}')
    return p


def repo_root(start):
    p = git(start, 'rev-parse', '--show-toplevel', check=False)
    if p.returncode != 0:
        raise Stopp('Kein Git-Repository.', 2)
    return p.stdout.strip()


def lade_manifest(root, run_id):
    if not re.fullmatch(r'[A-Za-z0-9._-]+', run_id) or run_id.startswith('.'):
        raise Stopp(f'Ungültige run_id: {run_id!r}', 2)
    pfad = os.path.join(root, 'tools', 'runs', run_id + '.json')
    if not os.path.isfile(pfad):
        raise Stopp(f'Manifest fehlt: tools/runs/{run_id}.json', 2)
    try:
        m = json.load(open(pfad, encoding='utf-8'))
    except Exception as e:
        raise Stopp(f'Manifest nicht lesbar: {e}', 2)
    if not isinstance(m, dict):
        raise Stopp('Manifest muss ein Objekt sein.', 2)
    if m.get('run_id') != run_id:
        raise Stopp(f'Manifest-run_id ({m.get("run_id")!r}) passt nicht zu {run_id!r}.', 2)
    for k in ('beschreibung', 'baseline', 'status'):
        if not isinstance(m.get(k), str) or not m[k]:
            raise Stopp(f'Manifest: Feld «{k}» fehlt oder ist leer.', 2)
    for k in ('commits', 'dateien', 'ausgeschlossen'):
        if not isinstance(m.get(k), list) or not all(isinstance(x, str) and x for x in m[k]):
            raise Stopp(f'Manifest: Feld «{k}» muss eine Liste von Texten sein.', 2)
    if not m['commits']:
        raise Stopp('Manifest: «commits» ist leer, nichts zurückzunehmen.', 2)
    return m, pfad


def dirty_dateien(root):
    """Ungesicherte Pfade (inkl. unversionierte) aus git status."""
    p = git(root, 'status', '--porcelain=v1', '-z', '--untracked-files=all')
    out, teile = set(), p.stdout.split('\0')
    i = 0
    while i < len(teile):
        t = teile[i]; i += 1
        if len(t) < 4: continue
        out.add(t[3:])
        if t[0] in 'RC': i += 1   # Umbenennung: zweiter Pfad folgt
    return out


def pfad_passt(pfad, muster):
    return any(pfad == m.rstrip('/') or pfad.startswith(m.rstrip('/') + '/') for m in muster)


def pruefe_commits(root, m):
    """Gibt [(sha, ist_merge, betreffzeile, dateien)] zurück oder stoppt."""
    res = []
    for c in m['commits']:
        p = git(root, 'rev-parse', '--verify', '--quiet', c + '^{commit}', check=False)
        if p.returncode != 0:
            raise Stopp(f'Commit existiert nicht: {c}')
        sha = p.stdout.strip()
        if git(root, 'merge-base', '--is-ancestor', sha, 'HEAD', check=False).returncode != 0:
            raise Stopp(f'Commit {c[:10]} ist kein Vorfahre von HEAD (anderer Branch?).')
        eltern = git(root, 'rev-list', '--parents', '-n1', sha).stdout.split()[1:]
        betreff = git(root, 'log', '-1', '--format=%s', sha).stdout.strip()
        if len(eltern) > 1:
            dat = git(root, 'diff', '--name-only', eltern[0], sha).stdout.split('\n')
        else:
            dat = git(root, 'show', '--name-only', '--format=', sha).stdout.split('\n')
        res.append((sha, len(eltern) > 1, betreff, [d for d in dat if d]))
    return res


def schon_zurueckgenommen(root, m, run_id):
    if m['status'] == STATUS_ERLEDIGT:
        return 'Manifest-Status ist «zurueckgenommen»'
    p = git(root, 'log', 'HEAD', '-n1', '--format=%h %s', '--fixed-strings', '--grep', f'Rücknahme {run_id}:', check=False)
    if p.stdout.strip():
        return f'Rücknahme-Commit im Verlauf: {p.stdout.strip()}'
    return None


def freier_port():
    for _ in range(50):
        s = socket.socket(); s.bind(('127.0.0.1', 0)); port = s.getsockname()[1]; s.close()
        if port + 10 > 65000: continue
        frei = True
        for q in range(port, port + 10):
            t = socket.socket()
            try: t.bind(('127.0.0.1', q))
            except OSError: frei = False
            finally: t.close()
            if not frei: break
        if frei: return port
    raise Stopp('Kein freier Port gefunden.')


def reverts_anwenden(wt, run_id, commits):
    """Gegen-Commits in umgekehrter Reihenfolge; bei Konflikt Stopp mit Dateiliste."""
    for sha, ist_merge, betreff, _dat in reversed(commits):
        args = ['revert', '--no-commit'] + (['-m', '1'] if ist_merge else []) + [sha]
        p = git(wt, *args, check=False)
        if p.returncode != 0:
            konflikt = [x for x in git(wt, 'diff', '--name-only', '--diff-filter=U', check=False).stdout.split('\n') if x]
            git(wt, 'revert', '--abort', check=False)
            detail = (p.stderr or p.stdout).strip().splitlines()
            raise Stopp(f'KONFLIKT beim Zurücknehmen von {sha[:10]} ({betreff}).\n  Betroffene Dateien: '
                        + (', '.join(konflikt) if konflikt else '(siehe Meldung)') + '\n  Git: ' + ' | '.join(detail[-3:]))
        if not git(wt, 'diff', '--cached', '--name-only').stdout.strip():
            git(wt, 'revert', '--abort', check=False)
            raise Stopp(f'Commit {sha[:10]} ({betreff}) hat keine Wirkung mehr (schon anderweitig zurückgenommen?).')
        git(wt, 'commit', '--no-verify', '-m', f'Rücknahme {run_id}: {betreff}', '-m', f'Nimmt Commit {sha} zurück (Durchlauf {run_id}).')


def temp_worktree(root, branch=None):
    d = tempfile.mkdtemp(prefix='savora-ruecknahme-')
    wt = os.path.join(d, 'kopie')
    args = ['worktree', 'add', '--quiet'] + (['-b', branch, wt] if branch else ['--detach', wt]) + ['HEAD']
    p = git(root, *args, check=False)
    if p.returncode != 0:
        shutil.rmtree(d, ignore_errors=True)
        raise Stopp(f'Temporäre Kopie nicht möglich: {(p.stderr or p.stdout).strip()}')
    return d, wt


def temp_entfernen(root, d, wt):
    git(root, 'worktree', 'remove', '--force', wt, check=False)
    if os.path.realpath(d).startswith(os.path.realpath(tempfile.gettempdir())) and os.path.basename(d).startswith('savora-ruecknahme-'):
        shutil.rmtree(d, ignore_errors=True)
    git(root, 'worktree', 'prune', check=False)


def schnelltests(wt):
    if not os.path.isfile(os.path.join(wt, 'tests', 'run_all.py')):
        return None, 'tests/run_all.py fehlt, Schnelltests übersprungen'
    port = freier_port()
    env = dict(os.environ, SAVORA_BASE_PORT=str(port))
    p = subprocess.run([sys.executable, 'tests/run_all.py', 'markers', 'paket2', 'shell'], cwd=wt, env=env, capture_output=True, text=True, timeout=1500)
    return p.returncode == 0, (p.stdout + p.stderr)[-1500:]


def main(argv):
    args = [a for a in argv if not a.startswith('--')]
    opts = {a for a in argv if a.startswith('--')}
    ok = {'--pruefen', '--ausfuehren', '--ohne-tests'}
    if len(args) != 1 or opts - ok or {'--pruefen', '--ausfuehren'} <= opts:
        print(__doc__.split('Das Werkzeug')[0]); return 2
    run_id = args[0]; ausfuehren = '--ausfuehren' in opts
    root = repo_root(os.getcwd())
    m, mpfad = lade_manifest(root, run_id)
    print(f'Durchlauf {run_id}: {m["beschreibung"]}')
    print(f'Modus: {"AUSFÜHREN" if ausfuehren else "Prüfen (Trockenlauf, ändert nichts)"}')

    bereits = schon_zurueckgenommen(root, m, run_id)
    if bereits:
        print(f'Bereits zurückgenommen ({bereits}). Nichts geändert.'); return 0
    branch = f'ruecknahme-{run_id}'
    if git(root, 'rev-parse', '--verify', '--quiet', f'refs/heads/{branch}', check=False).returncode == 0:
        raise Stopp(f'Branch {branch} existiert schon (Rücknahme vorbereitet, PR noch offen?). Nichts geändert.')

    commits = pruefe_commits(root, m)
    print(f'Commits (Anwendungsreihenfolge): ' + ', '.join(c[0][:10] for c in commits))
    betroffen = set(m['dateien']) | {d for c in commits for d in c[3]}
    rel_manifest = os.path.relpath(mpfad, root)
    dirty = dirty_dateien(root)
    blockiert = sorted(d for d in dirty if pfad_passt(d, betroffen) or d == rel_manifest)
    if blockiert:
        raise Stopp('Ungesicherte Änderungen an betroffenen Dateien, bitte zuerst sichern:\n  ' + '\n  '.join(blockiert))
    fremd = sorted(dirty - set(blockiert))
    if fremd:
        print(f'Hinweis: {len(fremd)} unbeteiligte ungesicherte Datei(en) bleiben unberührt: ' + ', '.join(fremd[:8]) + (' ...' if len(fremd) > 8 else ''))

    # Probe in temporärer Kopie
    d, wt = temp_worktree(root)
    try:
        reverts_anwenden(wt, run_id, commits)
        print('Probe in temporärer Kopie: Gegenänderung ohne Konflikt.')
        if '--ohne-tests' in opts:
            print('Schnelltests: ausgelassen (--ohne-tests).')
        else:
            ok_, info = schnelltests(wt)
            if ok_ is None: print('Schnelltests: ' + info)
            elif ok_: print('Schnelltests in der Kopie (markers, paket2, shell): grün.')
            else: raise Stopp('Schnelltests in der Kopie ROT:\n' + info)
    finally:
        temp_entfernen(root, d, wt)

    if not ausfuehren:
        print('\nProbe erfolgreich. Es wurde nichts geändert. Zum Ausführen: --ausfuehren'); return 0

    # Ausführung: eigener Branch in eigenem temporären Worktree, echter Arbeitsbaum bleibt unberührt
    d, wt = temp_worktree(root, branch)
    try:
        reverts_anwenden(wt, run_id, commits)
        m2 = dict(m); m2['status'] = STATUS_ERLEDIGT
        m2['zurueckgenommen_am'] = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
        m2['ruecknahme_branch'] = branch
        ziel = os.path.join(wt, rel_manifest)
        os.makedirs(os.path.dirname(ziel), exist_ok=True)
        with open(ziel, 'w', encoding='utf-8') as f:
            json.dump(m2, f, ensure_ascii=False, indent=2); f.write('\n')
        git(wt, 'add', '--', rel_manifest)
        git(wt, 'commit', '--no-verify', '-m', f'Rücknahme {run_id}: Manifest-Status auf zurueckgenommen gesetzt')
    except BaseException:
        temp_entfernen(root, d, wt)
        git(root, 'branch', '-D', branch, check=False)   # nur der eben selbst angelegte Branch
        raise
    temp_entfernen(root, d, wt)
    print(f'\nFERTIG: Branch {branch} mit {len(commits)} Gegen-Commit(s) und Manifest-Commit angelegt. Nicht gepusht, nicht gemergt.')
    print('Nächster Schritt (PR erstellen und mit Auto-Merge freigeben):')
    print(f'  git push -u origin {branch} && \\\n  GH_TOKEN="$(gh auth token --user YanisKe-ai)" gh pr create --head {branch} --title "Rücknahme {run_id}" --body "Nimmt den Durchlauf {run_id} zurück." && \\\n  GH_TOKEN="$(gh auth token --user YanisKe-ai)" gh pr merge {branch} --merge --auto')
    print('\nWichtig:')
    print(' - Live-Rücknahme läuft über den normalen Release-Weg (PR, Service-Worker-Version erhöhen).')
    print(' - Installierte PWAs aktualisieren sich erst beim nächsten Online-Start.')
    print(' - Es werden keine Browserdaten gelöscht.')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main(sys.argv[1:]))
    except Stopp as e:
        print(f'STOPP: {e}\nNichts im Arbeitsbaum geändert.', file=sys.stderr); sys.exit(e.code)
