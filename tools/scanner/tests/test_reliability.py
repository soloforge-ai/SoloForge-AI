import hashlib
import json
import subprocess
from pathlib import Path

import pytest

from tools.scanner import main as entry
from tools.scanner import scanner as scanner_module
from tools.scanner.config import PROJECT_ROOT
from tools.scanner.inventory import InventoryBuilder
from tools.scanner.builders.dependency_builder import DependencyBuilder
from tools.scanner.builders.reverse_dependency_builder import ReverseDependencyBuilder
from tools.scanner.builders.project_intelligence_builder import ProjectIntelligenceBuilder
from tools.scanner.provenance import snapshot
from tools.scanner.writers.status_writer import StatusWriter


def fixture_inventory(root):
    files = {
        'backend/owner_v2.py': 'def validate_owner():\n    return True\n',
        'frontend/lib/services/content_job_service.dart': 'class ContentJobService { void downloadReadyImage() {} }',
        'frontend/lib/services/owner_v2_session_service.dart': 'class OwnerV2SessionService {}',
        'frontend/lib/a.dart': "import './b.dart';\nclass A {}",
        'frontend/lib/b.dart': 'class B {}',
        'docs/note.md': '# Evidence',
    }
    for name, content in files.items():
        p = root / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    return InventoryBuilder().build([root / name for name in files], root=root)


def test_features_are_evidence_not_missing_or_complete(tmp_path):
    inventory = fixture_inventory(tmp_path)
    result = ProjectIntelligenceBuilder().build(inventory)
    for name in ('Authentication', 'Export'):
        assert result.feature_evidence[name]['state'] == 'NOT_VERIFIED'
        assert result.feature_evidence[name]['evidence_paths']
    assert result.feature_evidence['History']['state'] == 'UNKNOWN'
    assert result.missing_features == result.completed_features == []
    assert not any('Implement' in note for note in result.recommendations)
    empty = ProjectIntelligenceBuilder().build([])
    assert all(e['state'] == 'UNKNOWN' for e in empty.feature_evidence.values())


def test_python_and_unsupported_coverage_not_placeholders(tmp_path):
    inventory = fixture_inventory(tmp_path)
    python = next(i for i in inventory if i.extension == '.py')
    assert not python.classes and not python.methods
    assert python.evidence_state == 'UNKNOWN'
    assert python.parser_coverage == 'UNSUPPORTED'
    target = tmp_path / 'status.md'
    StatusWriter().write(inventory, target)
    report = target.read_text()
    assert 'UNKNOWN' in report and 'backend/owner_v2.py' in report
    assert not any(s in report for s in ('Placeholder', 'Completed', 'Implement '))
    assert str(tmp_path) not in report


def test_dependency_and_reverse_mapping_preserved(tmp_path):
    inventory = fixture_inventory(tmp_path)
    DependencyBuilder().build(inventory)
    ReverseDependencyBuilder().build(inventory)
    a = next(i for i in inventory if i.name == 'a.dart')
    b = next(i for i in inventory if i.name == 'b.dart')
    assert a.dependencies == ['frontend/lib/b.dart']
    assert b.used_by == ['frontend/lib/a.dart']
    assert a.classes == ['A']


def git(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], text=True).strip()


def test_provenance_git_clean_dirty_detached_and_missing(tmp_path):
    git(tmp_path, 'init', '-q')
    git(tmp_path, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.test',
        'commit', '--allow-empty', '-qm', 'fixture')
    git(tmp_path, 'remote', 'add', 'origin', 'https://github.com/soloforge-ai/SoloForge-AI.git')
    clean = snapshot(tmp_path, [])
    assert clean['commit_sha'] == git(tmp_path, 'rev-parse', 'HEAD')
    assert clean['branch'] == git(tmp_path, 'branch', '--show-current')
    assert clean['repository'] == 'soloforge-ai/SoloForge-AI'
    assert clean['dirty'] is False
    (tmp_path / 'untracked').write_text('fixture')
    assert snapshot(tmp_path, [])['dirty'] is True
    git(tmp_path, 'checkout', '--detach', '-q')
    assert snapshot(tmp_path, [])['branch'] == 'DETACHED'
    git(tmp_path, 'remote', 'set-url', 'origin', 'https://credential:token@github.com/private/repo.git')
    assert snapshot(tmp_path, [])['repository'] == 'UNKNOWN'
    child = tmp_path / 'child'
    child.mkdir()
    unknown = snapshot(child, [])
    assert unknown['commit_sha'] == unknown['dirty'] == 'UNKNOWN'
    assert str(tmp_path) not in json.dumps(unknown)


def test_git_unavailable_is_unknown(monkeypatch, tmp_path):
    def unavailable(*args, **kwargs):
        raise FileNotFoundError('git unavailable')
    monkeypatch.setattr(subprocess, 'run', unavailable)
    result = snapshot(tmp_path, [])
    assert result['commit_sha'] == result['repository'] == result['dirty'] == 'UNKNOWN'


def test_default_execution_preserves_docs_and_source(monkeypatch, tmp_path):
    fixture_inventory(tmp_path)
    docs = tmp_path / 'docs'
    for name in ('CURRENT_SPRINT.md', 'ROADMAP.md', 'ARCHITECTURE.md', 'PROJECT_INDEX.md'):
        (docs / name).write_text('owner-maintained')
    before = {p.relative_to(tmp_path): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in tmp_path.rglob('*') if p.is_file()}
    monkeypatch.setattr(entry, 'PROJECT_ROOT', tmp_path)
    monkeypatch.setattr(scanner_module, 'PROJECT_ROOT', tmp_path)
    original_build = InventoryBuilder.build
    monkeypatch.setattr(InventoryBuilder, 'build', lambda self, files: original_build(self, files, root=tmp_path))
    entry.main([])
    for path, digest in before.items():
        assert hashlib.sha256((tmp_path / path).read_bytes()).hexdigest() == digest
    output = tmp_path / 'tools/scanner/output'
    data = json.loads((output / 'project_inventory.json').read_text())
    assert data['provenance']['commit_sha'] == 'UNKNOWN'
    assert data['provenance']['parser_coverage']['UNSUPPORTED'] >= 1
    for p in output.glob('*.md'):
        text = p.read_text()
        assert 'Source:' in text
        assert str(tmp_path) not in text
        assert 'Implement ' not in text
    with pytest.raises(SystemExit):
        entry.main(['--output-dir', str(docs)])


def test_symlink_report_target_rejected(monkeypatch, tmp_path):
    monkeypatch.setattr(entry, 'PROJECT_ROOT', tmp_path)
    out = tmp_path / 'tools/scanner/output'
    out.mkdir(parents=True)
    owner = tmp_path / 'owner.md'
    owner.write_text('preserve')
    (out / 'PROJECT_STATUS.md').symlink_to(owner)
    with pytest.raises(SystemExit):
        entry.main([])
    assert owner.read_text() == 'preserve'


def test_real_auth_export_paths_and_scanner_privacy(tmp_path):
    names = ['backend/asset_forge/backend/owner_v2.py',
             'frontend/lib/services/content_job_service.dart']
    result = ProjectIntelligenceBuilder().build(InventoryBuilder().build([PROJECT_ROOT / p for p in names]))
    assert all(result.feature_evidence[n]['state'] == 'NOT_VERIFIED' for n in ('Authentication', 'Export'))
    (tmp_path / 'backend').mkdir()
    (tmp_path / 'backend/.env.json').write_text('secret')
    (tmp_path / 'backend/secrets.json').write_text('secret')
    (tmp_path / 'backend/ok.py').write_text('pass')
    with pytest.MonkeyPatch.context() as m:
        m.setattr(scanner_module, 'PROJECT_ROOT', tmp_path)
        assert [p.name for p in scanner_module.ProjectScanner().scan()] == ['ok.py']


@pytest.mark.parametrize('parent_link', [False, True])
def test_output_directory_symlinks_cannot_redirect_to_docs(monkeypatch, tmp_path, parent_link):
    monkeypatch.setattr(entry, 'PROJECT_ROOT', tmp_path)
    docs = tmp_path / 'docs'
    docs.mkdir()
    protected = docs / 'ARCHITECTURE.md'
    protected.write_text('owner-maintained')
    if parent_link:
        (tmp_path / 'tools').mkdir()
        (tmp_path / 'tools/scanner').symlink_to(docs, target_is_directory=True)
    else:
        (tmp_path / 'tools/scanner').mkdir(parents=True)
        (tmp_path / 'tools/scanner/output').symlink_to(docs, target_is_directory=True)
    before = {p.name: p.read_bytes() for p in docs.iterdir()}
    with pytest.raises(SystemExit):
        entry.main([])
    assert {p.name: p.read_bytes() for p in docs.iterdir()} == before


def test_external_symlink_parent_and_traversal_rejected(monkeypatch, tmp_path):
    root = tmp_path / 'repo'
    root.mkdir()
    docs = root / 'docs'
    docs.mkdir()
    link = tmp_path / 'redirect'
    link.symlink_to(docs, target_is_directory=True)
    monkeypatch.setattr(entry, 'PROJECT_ROOT', root)
    for out in (link / 'reports', root / 'tools/scanner/output/../../../docs'):
        with pytest.raises(SystemExit):
            entry.main(['--output-dir', str(out)])
    assert list(docs.iterdir()) == []


def test_writer_failure_preserves_previous_complete_set(monkeypatch, tmp_path):
    out = tmp_path / 'reports'
    out.mkdir()
    for name in ('SNAPSHOT.json', 'PROJECT_STATUS.md', 'project_inventory.json', 'unrelated.txt'):
        (out / name).write_text('previous complete content')
    before = {p.name: p.read_bytes() for p in out.iterdir()}
    monkeypatch.setattr(entry.ProjectScanner, 'scan', lambda *a, **kw: [])
    def fail(*args, **kwargs):
        raise OSError('injected writer failure')
    monkeypatch.setattr(entry.StatusWriter, 'write', fail)
    with pytest.raises(OSError, match='injected'):
        entry.main(['--output-dir', str(out)])
    assert {p.name: p.read_bytes() for p in out.iterdir()} == before
    assert not list(tmp_path.glob('.scanner-stage-*'))


def test_publication_failure_marks_set_invalid(monkeypatch, tmp_path):
    out = tmp_path / 'reports'
    out.mkdir()
    (out / 'SNAPSHOT.json').write_text('{"commit_sha":"previous"}')
    monkeypatch.setattr(entry.ProjectScanner, 'scan', lambda *a, **kw: [])
    replace = entry.os.replace
    def fail_on_report(src, dst):
        if Path(dst).name == 'PROJECT_STATUS.md':
            raise OSError('injected publication failure')
        return replace(src, dst)
    monkeypatch.setattr(entry.os, 'replace', fail_on_report)
    with pytest.raises(OSError, match='publication'):
        entry.main(['--output-dir', str(out)])
    assert json.loads((out / 'SNAPSHOT.json').read_text())['state'] == 'INVALID'
    assert not list(tmp_path.glob('.scanner-stage-*'))


def test_successful_external_publication(monkeypatch, tmp_path):
    out = tmp_path / 'reports'
    monkeypatch.setattr(entry.ProjectScanner, 'scan', lambda *a, **kw: [])
    entry.main(['--output-dir', str(out)])
    data = json.loads((out / 'SNAPSHOT.json').read_text())
    assert data['commit_sha'] == git(PROJECT_ROOT, 'rev-parse', 'HEAD')
    assert len(list(out.iterdir())) == 9
    assert not list(tmp_path.glob('.scanner-stage-*'))


def test_unicode_branch_provenance(tmp_path):
    git(tmp_path, 'init', '-q')
    git(tmp_path, '-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.test',
        'commit', '--allow-empty', '-qm', 'fixture')
    git(tmp_path, 'checkout', '-qb', 'feature/ทดสอบ')
    assert snapshot(tmp_path, [])['branch'] == 'feature/ทดสอบ'


def test_symbolic_ref_error_is_unknown_not_detached(monkeypatch):
    real_run = subprocess.run
    def fail_symbolic_ref(args, **kwargs):
        if 'symbolic-ref' in args:
            raise subprocess.CalledProcessError(128, args)
        return real_run(args, **kwargs)
    monkeypatch.setattr(subprocess, 'run', fail_symbolic_ref)
    # Simulate an attached HEAD reported by the independent confirmation query.
    def attached_ref(args, **kwargs):
        if '--abbrev-ref' in args:
            return subprocess.CompletedProcess(args, 0, stdout='feature/attached\n')
        return fail_symbolic_ref(args, **kwargs)
    monkeypatch.setattr(subprocess, 'run', attached_ref)
    assert snapshot(PROJECT_ROOT, [])['branch'] == 'UNKNOWN'


def test_all_branch_queries_failing_are_unknown(monkeypatch):
    real_run = subprocess.run
    def fail_branch(args, **kwargs):
        if 'symbolic-ref' in args or '--abbrev-ref' in args:
            raise subprocess.CalledProcessError(128, args)
        return real_run(args, **kwargs)
    monkeypatch.setattr(subprocess, 'run', fail_branch)
    assert snapshot(PROJECT_ROOT, [])['branch'] == 'UNKNOWN'
