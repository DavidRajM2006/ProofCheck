from __future__ import annotations

from pathlib import PurePosixPath

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.api.serialize import analysis_out, claim_out, evidence_document_out, report_out
from app.config import Settings
from app.db.models import (
    Analysis,
    AssessmentEvidence,
    AuditEvent,
    Claim,
    ClaimAssessment,
    EvidencePassage,
    Source,
    SubmittedDocument,
    UserFeedback,
    utcnow,
)
from app.db.session import get_db
from app.ingest.corpus import SourceInput, store_source
from app.pipeline.check import check_claim
from app.pipeline.extract import extract_claims
from app.pipeline.text import normalize_ws, sha256_text
from app.providers.llm import LLMProvider
from app.providers.search import SearchProvider
from app.schemas.api import (
    AnalysisOut,
    ClaimCreate,
    ClaimOut,
    ClaimUpdate,
    ConfigOut,
    CreateAnalysisRequest,
    EvidenceDocumentOut,
    FeedbackIn,
    ReportOut,
    SourceOut,
)
from app.security.rate_limit import client_id, limiter
from app.security.sanitize import UploadError, clean_text, parse_upload
from app.security.url_fetch import FetchError, UnsafeURLError, fetch_url

router = APIRouter(prefix="/api")


def settings_dep(request: Request) -> Settings:
    return request.app.state.settings


def llm_dep(request: Request) -> LLMProvider:
    return request.app.state.llm


def search_dep(request: Request) -> SearchProvider | None:
    return request.app.state.search


def rate_limited(request: Request, settings: Settings = Depends(settings_dep)) -> str:
    cid = client_id(request)
    limiter.check(cid, "general", settings.rate_limit_per_minute)
    return cid


def heavy_rate_limited(request: Request, settings: Settings = Depends(settings_dep)) -> str:
    cid = rate_limited(request, settings)
    limiter.check(cid, "heavy", settings.rate_limit_heavy_per_minute)
    return cid


def audit(db: Session, event_type: str, actor: str | None, analysis_id: str | None = None, **payload) -> None:
    db.add(AuditEvent(event_type=event_type, actor=actor, analysis_id=analysis_id, payload=payload))


def _get_analysis(db: Session, analysis_id: str) -> Analysis:
    a = db.get(Analysis, analysis_id)
    if a is None:
        raise HTTPException(404, "analysis not found")
    return a


def _validate_claim_text(text: str, settings: Settings) -> str:
    t = normalize_ws(text)
    if len(t) < 10:
        raise HTTPException(422, "claim is too short")
    if len(t) > settings.max_claim_chars:
        raise HTTPException(422, f"claim exceeds {settings.max_claim_chars} characters")
    return t


@router.get("/health")
def health(db: Session = Depends(get_db)) -> dict:
    db.execute(select(1))
    return {"status": "ok"}


@router.get("/config", response_model=ConfigOut)
def config(
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    llm: LLMProvider = Depends(llm_dep),
    search: SearchProvider | None = Depends(search_dep),
) -> ConfigOut:
    return ConfigOut(
        llm_provider=llm.name,
        llm_active=not llm.name.startswith("local"),
        search_provider=search.name if search else "none",
        search_is_mock=bool(search and search.is_mock),
        url_fetch_enabled=settings.url_fetch_enabled,
        max_text_chars=settings.max_text_chars,
        max_upload_bytes=settings.max_upload_bytes,
        max_claims=settings.max_claims,
        max_claim_chars=settings.max_claim_chars,
        max_evidence_documents=settings.max_evidence_documents,
        # The shared corpus only: documents added by users are private to their analysis.
        corpus_sources=db.scalar(select(func.count(Source.id)).where(Source.analysis_id.is_(None))) or 0,
        corpus_passages=db.scalar(
            select(func.count(EvidencePassage.id)).join(Source).where(Source.analysis_id.is_(None))
        ) or 0,
    )


def _create(
    db: Session,
    settings: Settings,
    llm: LLMProvider,
    actor: str,
    text: str,
    input_type: str,
    title: str | None,
    source_url: str | None = None,
    final_url: str | None = None,
    filename: str | None = None,
    content_type: str | None = None,
) -> AnalysisOut:
    text = clean_text(text)
    if not text:
        raise HTTPException(422, "no text to analyse")
    if len(text) > settings.max_text_chars:
        raise HTTPException(413, f"text exceeds {settings.max_text_chars} characters")
    extracted, provider_name, notices = extract_claims(text, llm, settings.max_claims)
    a = Analysis(title=(title or "")[:300] or None, extraction_provider=provider_name)
    a.document = SubmittedDocument(
        input_type=input_type,
        source_url=source_url,
        final_url=final_url,
        filename=filename,
        content_type=content_type,
        text=text,
        sha256=sha256_text(text),
        char_count=len(text),
        fetched_at=utcnow() if input_type == "url" else None,
    )
    for i, c in enumerate(extracted):
        a.claims.append(
            Claim(position=i, text=c.text, extracted_text=c.text, origin="extracted", doc_start=c.doc_start, doc_end=c.doc_end)
        )
    db.add(a)
    db.flush()
    if not extracted:
        notices.append("No checkable factual claims were found. You can add claims manually.")
    audit(db, "analysis_created", actor, a.id, input_type=input_type, claims=len(extracted), provider=provider_name)
    db.commit()
    db.refresh(a)
    return analysis_out(a, notices)


@router.post("/analyses", response_model=AnalysisOut, status_code=201)
def create_analysis(
    body: CreateAnalysisRequest,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    llm: LLMProvider = Depends(llm_dep),
    actor: str = Depends(heavy_rate_limited),
) -> AnalysisOut:
    if bool(body.text) == bool(body.url):
        raise HTTPException(422, "provide exactly one of 'text' or 'url'")
    if body.text is not None:
        if len(body.text) > settings.max_text_chars:
            raise HTTPException(413, f"text exceeds {settings.max_text_chars} characters")
        return _create(db, settings, llm, actor, body.text, "text", body.title)

    if not settings.url_fetch_enabled:
        raise HTTPException(403, "URL ingestion is disabled on this server; paste the text instead.")
    try:
        page = fetch_url(
            body.url or "",
            timeout_s=settings.url_fetch_timeout_s,
            max_bytes=settings.url_fetch_max_bytes,
            max_redirects=settings.url_fetch_max_redirects,
        )
    except UnsafeURLError as e:
        audit(db, "url_rejected", actor, None, reason=str(e))
        db.commit()
        raise HTTPException(400, f"URL not allowed: {e}") from e
    except FetchError as e:
        raise HTTPException(422, f"Could not ingest the page: {e}. You can paste the text instead.") from e
    return _create(
        db, settings, llm, actor, page.text[: settings.max_text_chars], "url", body.title or page.title,
        source_url=page.requested_url, final_url=page.final_url, content_type=page.content_type,
    )


@router.post("/analyses/upload", response_model=AnalysisOut, status_code=201)
async def upload_analysis(
    file: UploadFile = File(...),
    title: str | None = Form(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    llm: LLMProvider = Depends(llm_dep),
    actor: str = Depends(heavy_rate_limited),
) -> AnalysisOut:
    data = await file.read(settings.max_upload_bytes + 1)
    try:
        text = parse_upload(file.filename or "", data, settings.max_upload_bytes)
    except UploadError as e:
        raise HTTPException(413 if "exceeds" in str(e) else 415, str(e)) from e
    return _create(
        db, settings, llm, actor, text, "file", title or file.filename,
        filename=(file.filename or "")[:255], content_type=file.content_type,
    )


@router.get("/analyses/{analysis_id}", response_model=AnalysisOut)
def get_analysis(analysis_id: str, db: Session = Depends(get_db), _: str = Depends(rate_limited)) -> AnalysisOut:
    return analysis_out(_get_analysis(db, analysis_id))


def _clear_assessments(db: Session, analysis: Analysis) -> None:
    """The evidence changed, so earlier results no longer describe it. The audit log keeps the event."""
    ids = select(ClaimAssessment.id).join(Claim).where(Claim.analysis_id == analysis.id)
    db.execute(delete(AssessmentEvidence).where(AssessmentEvidence.assessment_id.in_(ids)))
    for c in analysis.claims:
        c.assessments.clear()
    analysis.status = "draft"
    db.flush()


@router.post("/analyses/{analysis_id}/documents", response_model=EvidenceDocumentOut, status_code=201)
async def add_evidence_document(
    analysis_id: str,
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    actor: str = Depends(heavy_rate_limited),
) -> EvidenceDocumentOut:
    """Add a document as evidence. Only this analysis can use it, and then uses nothing else."""
    a = _get_analysis(db, analysis_id)
    data = await file.read(settings.max_upload_bytes + 1)
    try:
        text = parse_upload(file.filename or "", data, settings.max_upload_bytes)
    except UploadError as e:
        raise HTTPException(413 if "exceeds" in str(e) else 415, str(e)) from e
    if not text:
        raise HTTPException(422, "the document contains no text")
    if len(text) > settings.max_text_chars:
        raise HTTPException(413, f"document exceeds {settings.max_text_chars} characters")
    if len(a.evidence_documents) >= settings.max_evidence_documents:
        raise HTTPException(422, f"an analysis can have at most {settings.max_evidence_documents} documents")
    name = normalize_ws(clean_text(PurePosixPath((file.filename or "").replace("\\", "/")).name))[:200]
    src, created = store_source(
        db,
        SourceInput(
            origin="user_document",
            title=name or "Your document",
            text=text,
            licence="provided by the user",
            provenance_note="Uploaded by the user as evidence for this analysis. Not verified by ProofCheck.",
            analysis_id=a.id,
        ),
    )
    if not created:
        raise HTTPException(409, "this document was already added")
    _clear_assessments(db, a)
    audit(db, "evidence_document_added", actor, a.id, source_id=src.id, chars=len(text))
    db.commit()
    db.refresh(src)
    return evidence_document_out(src)


@router.delete("/analyses/{analysis_id}/documents/{source_id}", status_code=204)
def delete_evidence_document(
    analysis_id: str, source_id: str, db: Session = Depends(get_db), actor: str = Depends(rate_limited)
) -> None:
    a = _get_analysis(db, analysis_id)
    src = db.get(Source, source_id)
    if src is None or src.analysis_id != a.id:
        raise HTTPException(404, "document not found")
    _clear_assessments(db, a)
    audit(db, "evidence_document_deleted", actor, a.id, source_id=src.id)
    db.delete(src)
    db.commit()


@router.post("/analyses/{analysis_id}/claims", response_model=ClaimOut, status_code=201)
def add_claim(
    analysis_id: str,
    body: ClaimCreate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    actor: str = Depends(rate_limited),
) -> ClaimOut:
    a = _get_analysis(db, analysis_id)
    if len(a.claims) >= settings.max_claims:
        raise HTTPException(422, f"an analysis can have at most {settings.max_claims} claims")
    text = _validate_claim_text(body.text, settings)
    pos = max((c.position for c in a.claims), default=-1) + 1
    c = Claim(analysis_id=a.id, position=pos, text=text, origin="user_added")
    db.add(c)
    db.flush()
    audit(db, "claim_added", actor, a.id, claim_id=c.id, text=text)
    db.commit()
    db.refresh(c)
    return claim_out(c)


@router.patch("/claims/{claim_id}", response_model=ClaimOut)
def update_claim(
    claim_id: str,
    body: ClaimUpdate,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    actor: str = Depends(rate_limited),
) -> ClaimOut:
    c = db.get(Claim, claim_id)
    if c is None:
        raise HTTPException(404, "claim not found")
    text = _validate_claim_text(body.text, settings)
    old = c.text
    if text != old:
        c.text = text
        if c.origin == "extracted":
            c.origin = "user_edited"
        audit(db, "claim_edited", actor, c.analysis_id, claim_id=c.id, old=old, new=text)
    db.commit()
    db.refresh(c)
    return claim_out(c)


@router.delete("/claims/{claim_id}", status_code=204)
def delete_claim(claim_id: str, db: Session = Depends(get_db), actor: str = Depends(rate_limited)) -> None:
    c = db.get(Claim, claim_id)
    if c is None:
        raise HTTPException(404, "claim not found")
    audit(db, "claim_deleted", actor, c.analysis_id, claim_id=c.id, text=c.text)
    db.delete(c)
    db.commit()


@router.post("/analyses/{analysis_id}/check", response_model=ReportOut)
def run_check(
    analysis_id: str,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    llm: LLMProvider = Depends(llm_dep),
    search: SearchProvider | None = Depends(search_dep),
    actor: str = Depends(heavy_rate_limited),
) -> ReportOut:
    a = _get_analysis(db, analysis_id)
    if not a.claims:
        raise HTTPException(422, "there are no claims to check")
    for c in a.claims:
        check_claim(db, c, settings, llm, search)
    a.status = "checked"
    audit(db, "check_run", actor, a.id, claims=len(a.claims), search=search.name if search else "none")
    db.commit()
    db.expire_all()
    return report_out(_get_analysis(db, analysis_id))


@router.get("/analyses/{analysis_id}/report", response_model=ReportOut)
def get_report(analysis_id: str, db: Session = Depends(get_db), _: str = Depends(rate_limited)) -> ReportOut:
    return report_out(_get_analysis(db, analysis_id))


@router.get("/sources/{source_id}", response_model=SourceOut)
def get_source(source_id: str, db: Session = Depends(get_db), _: str = Depends(rate_limited)) -> SourceOut:
    s = db.get(Source, source_id)
    if s is None:
        raise HTTPException(404, "source not found")
    return SourceOut.model_validate(s)


@router.get("/sources/{source_id}/text")
def get_source_text(source_id: str, db: Session = Depends(get_db), _: str = Depends(rate_limited)) -> dict:
    """The full stored text that cited passages were sliced from (for inspection)."""
    s = db.get(Source, source_id)
    if s is None:
        raise HTTPException(404, "source not found")
    return {
        "id": s.id,
        "title": s.title,
        "text": s.text,
        "passages": [{"id": p.id, "index": p.passage_index, "start": p.char_start, "end": p.char_end} for p in s.passages],
    }


@router.post("/feedback", status_code=201)
def feedback(
    body: FeedbackIn,
    db: Session = Depends(get_db),
    settings: Settings = Depends(settings_dep),
    actor: str = Depends(rate_limited),
) -> dict:
    _get_analysis(db, body.analysis_id)
    if body.comment and len(body.comment) > settings.max_feedback_chars:
        raise HTTPException(413, "comment too long")
    if body.claim_id:
        c = db.get(Claim, body.claim_id)
        if c is None or c.analysis_id != body.analysis_id:
            raise HTTPException(422, "claim does not belong to this analysis")
    if body.assessment_id:
        asm = db.get(ClaimAssessment, body.assessment_id)
        if asm is None or asm.claim.analysis_id != body.analysis_id:
            raise HTTPException(422, "assessment does not belong to this analysis")
    fb = UserFeedback(
        analysis_id=body.analysis_id,
        claim_id=body.claim_id,
        assessment_id=body.assessment_id,
        rating=body.rating,
        comment=clean_text(body.comment) if body.comment else None,
    )
    db.add(fb)
    db.flush()
    audit(db, "feedback", actor, body.analysis_id, feedback_id=fb.id, rating=body.rating)
    db.commit()
    return {"id": fb.id}
