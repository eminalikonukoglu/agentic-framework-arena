"""Agentic Arena Command Line Interface (CLI) application."""

from pathlib import Path
import sys
import click
import yaml
from arena_contracts import TaskSpec

# F-17: cp1254 consoles crash on ✓/✗ glyphs (and crash again inside except blocks).
# Force UTF-8 with replacement characters for both streams, at import time.
for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        try:
            _stream.reconfigure(encoding="utf-8", errors="replace")
        except (ValueError, OSError):  # e.g. closed stream in odd embedding contexts
            pass


@click.group()
@click.version_option(version="0.1.0")
def cli() -> None:
    """Agentic Arena CLI: One task. One model. Ten frameworks. Measurable results."""
    pass


@cli.command("frameworks")
def list_frameworks() -> None:
    """List all registered agent frameworks and their status."""
    catalog_path = Path("registry/framework-catalog.yaml")
    if not catalog_path.exists():
        click.echo("Error: Framework catalog not found.")
        sys.exit(1)

    with open(catalog_path, encoding="utf-8") as f:
        data = yaml.safe_load(f)

    click.echo(f"{'ID':<18} {'NAME':<24} {'RUNTIME':<12} {'PARADIGM':<28} {'STATUS'}")
    click.echo("-" * 92)
    for fw in data.get("frameworks", []):
        click.echo(
            f"{fw['id']:<18} {fw['name']:<24} {fw['runtime']:<12} {fw['paradigm']:<28} {fw['status']}"
        )


@cli.command("validate-spec")
@click.argument("spec_path", type=click.Path(exists=True))
def validate_spec(spec_path: str) -> None:
    """Validate a TaskSpec YAML file against schema and security policies."""
    with open(spec_path, encoding="utf-8") as f:
        raw_data = yaml.safe_load(f)

    try:
        spec = TaskSpec(**raw_data)
        click.echo(click.style(f"✓ TaskSpec valid for project: '{spec.project_id}'", fg="green"))
        click.echo(f"  Revision: {spec.revision}")
        click.echo(f"  Frameworks: {', '.join(spec.frameworks)}")
        click.echo(f"  Comparison mode: {spec.comparison_mode}")
    except Exception as e:
        click.echo(click.style(f"✗ TaskSpec validation failed: {e}", fg="red"))
        sys.exit(1)


# ---- F-29: the commands promised by docs/plans (F3.17/F5.10) now exist for real ----

DEFAULT_API = "http://127.0.0.1:8080"


def _request(method: str, path: str, *, json_body: dict | None = None) -> tuple[int, dict | list]:
    """Tiny stdlib HTTP client — keeps the CLI dependency-free (click/pyyaml only).

    Deployment uyumu (denetim bulgusu): API adresi ``ARENA_API_URL`` ile,
    opt-in token auth'u (``ARENA_API_TOKEN``) ise Bearer başlığıyla desteklenir;
    aksi halde token açıkken her CLI komutu 401 alırdı.
    """
    import json as _json
    import os
    import urllib.error
    import urllib.request

    base = os.environ.get("ARENA_API_URL", "").strip().rstrip("/") or DEFAULT_API
    url = f"{base}{path}"
    data = _json.dumps(json_body).encode("utf-8") if json_body is not None else None
    headers = {"Content-Type": "application/json"} if data is not None else {}
    token = os.environ.get("ARENA_API_TOKEN", "").strip()
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=180) as response:
            raw = response.read().decode("utf-8")
            return response.status, (_json.loads(raw) if raw else {})
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            return exc.code, _json.loads(raw)
        except ValueError:
            return exc.code, {"message": raw[:200]}


def _fail(code: int, payload: dict | list) -> None:
    message = payload.get("message") if isinstance(payload, dict) else None
    detail = payload.get("detail") if isinstance(payload, dict) else None
    click.echo(click.style(f"✗ API hatası [{code}]: {message or detail or payload}", fg="red"))
    sys.exit(1)


@cli.command("doctor")
def doctor() -> None:
    """Check the Arena API's real health: readyz, fixture integrity, persistence, model lock."""
    code, body = _request("GET", "/readyz")
    if code != 200:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(click.style("✓ API hazır (/readyz)", fg="green"))
    for key, label in (
        ("persist_healthy", "Kalıcılık sağlıklı"),
        ("fixture_verified", "Fixture bütünlüğü"),
        ("last_persist_error", "Son kalıcılık hatası"),
    ):
        value = body.get(key)
        click.echo(f"  {label}: {value if value is not None else '—'}")

    code, body = _request("GET", "/v1/system/status")
    if code != 200:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(f"  API durumu: {body.get('api')}")
    click.echo(f"  Framework sayısı: {body.get('frameworks')}")
    click.echo(f"  Deney sayısı: {body.get('experiments')}")
    click.echo(f"  Kilitli model: {body.get('model_id', '—')}")


@cli.group("experiment")
def experiment() -> None:
    """Create, build, run and inspect experiments through the API."""


@experiment.command("create")
@click.option("--spec", "spec_path", required=True, type=click.Path(exists=True), help="TaskSpec YAML dosyası")
@click.option("--approve", is_flag=True, default=False, help="Şartnameyi açıkça onayla (otomatik onay yoktur)")
def experiment_create(spec_path: str, approve: bool) -> None:
    """Create a project + spec (+ optionally an approved experiment) from a TaskSpec YAML."""
    with open(spec_path, encoding="utf-8") as f:
        spec = TaskSpec(**yaml.safe_load(f))

    task_data = dict(spec.task)
    task_data.setdefault("frameworks", spec.frameworks)

    code, project = _request("POST", "/v1/projects", json_body={"name": spec.project_id})
    if code != 201:
        _fail(code, project if isinstance(project, dict) else {})
    click.echo(f"Proje: {project['id']}")

    code, created_spec = _request("POST", f"/v1/projects/{project['id']}/specs", json_body={"task_data": task_data})
    if code != 201:
        _fail(code, created_spec if isinstance(created_spec, dict) else {})
    click.echo(f"Şartname: {created_spec['id']} (hash {created_spec['spec_hash'][:12]}…)")

    if not approve:
        click.echo("Onay bekleniyor (--approve ile şartnameyi açıkça onaylayın).")
        return

    code, approved = _request(
        "POST", f"/v1/specs/{created_spec['id']}/approve?expected_hash={created_spec['spec_hash']}"
    )
    if code != 200:
        _fail(code, approved if isinstance(approved, dict) else {})

    code, exp = _request("POST", "/v1/experiments", json_body={"spec_id": created_spec["id"]})
    if code != 201:
        _fail(code, exp if isinstance(exp, dict) else {})
    click.echo(f"Deney: {exp['id']} (durum: {exp['status']})")


@experiment.command("build")
@click.argument("experiment_id")
def experiment_build(experiment_id: str) -> None:
    """Build the worker bundles for an experiment (202 Accepted)."""
    code, body = _request("POST", f"/v1/experiments/{experiment_id}/build")
    if code != 202:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(click.style(f"✓ Build kuyruğa alındı ({experiment_id})", fg="green"))


@experiment.command("run")
@click.argument("experiment_id")
def experiment_run(experiment_id: str) -> None:
    """Start (or resume) an experiment run (202 Accepted)."""
    code, body = _request("POST", f"/v1/experiments/{experiment_id}/run")
    if code != 202:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(click.style(f"✓ Koşu başlatıldı ({experiment_id})", fg="green"))
    click.echo("Durum: arena experiment status " + experiment_id)


@experiment.command("status")
@click.argument("experiment_id")
def experiment_status(experiment_id: str) -> None:
    """Print the experiment's live status and per-framework progress."""
    code, body = _request("GET", f"/v1/experiments/{experiment_id}")
    if code != 200:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(f"Durum: {body['status']}  (model: {body.get('model_snapshot', '—')})")
    for cand in body.get("candidate_details", []):
        click.echo(
            f"  {cand['framework_id']:<18} {cand['status']:<10} "
            f"rep {cand['progress']['repetitions_done']}/{cand['progress']['repetitions_total']}"
        )
    if body.get("error"):
        click.echo(click.style(f"  Hata: {body['error']}", fg="red"))


@experiment.command("report")
@click.argument("experiment_id")
def experiment_report(experiment_id: str) -> None:
    """Compute and print the weighted ranking for a finished experiment."""
    code, body = _request("POST", f"/v1/experiments/{experiment_id}/rankings", json_body={})
    if code != 200:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(f"Sıralama durumu: {body.get('status')}")
    if body.get("message"):
        click.echo(f"  {body['message']}")
    for i, row in enumerate(body.get("ranked", []), start=1):
        click.echo(
            f"  {i}. {row['framework_id']:<18} puan={row['total_score']:.2f} "
            f"(kalite {row['breakdown']['quality']:.1f}, hız {row['breakdown']['speed']:.1f}, "
            f"token {row['breakdown']['token']:.1f}, güvenilirlik {row['breakdown']['reliability']:.1f})"
        )
    if body.get("ineligible"):
        click.echo(f"  Elenanlar: {', '.join(body['ineligible'])}")


@cli.command("export")
@click.argument("candidate_id")
@click.option("--format", "fmt", default="zip", type=click.Choice(["zip", "docker", "poetry"]), show_default=True)
def export_candidate(candidate_id: str, fmt: str) -> None:
    """Export a candidate's standalone project bundle (zip/docker/poetry)."""
    code, body = _request("POST", f"/v1/candidates/{candidate_id}/exports?format={fmt}")
    if code != 201:
        _fail(code, body if isinstance(body, dict) else {})
    click.echo(click.style("✓ Dışa aktarıldı", fg="green"))
    click.echo(f"  Dosya: {body['filename']} ({body['size_bytes']} bayt)")
    click.echo(f"  SHA256: {body['sha256']}")
    click.echo(f"  Secret taraması: {body['secrets_found']} bulgu")


if __name__ == "__main__":
    cli()
