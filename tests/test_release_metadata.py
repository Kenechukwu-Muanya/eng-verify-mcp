from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_version_is_0_1_1_everywhere():
    assert 'version = "0.1.1"' in (ROOT / "pyproject.toml").read_text()
    assert '__version__ = "0.1.1"' in (
        ROOT / "src/eng_verify/__init__.py"
    ).read_text()


def test_publish_workflow_only_runs_for_version_tags():
    workflow = (ROOT / ".github/workflows/publish.yml").read_text()
    assert "if: startsWith(github.event.release.tag_name, 'v')" in workflow


def test_changelog_documents_0_1_1():
    changelog = (ROOT / "CHANGELOG.md").read_text()
    assert "## [0.1.1]" in changelog
    assert "dimensionality" in changelog.lower()
    assert "benchmark-v1-frozen" in changelog
