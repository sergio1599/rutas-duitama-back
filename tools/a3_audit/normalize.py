"""Apply explicit historical traversal evidence without topology inference."""

from .models import (
    Coordinate, NormalizationResult, OrderedOccurrence, OrderEvidence, Segment,
    SourceDataset, SourceId,
)


def normalize(dataset: SourceDataset, evidence: OrderEvidence | None) -> NormalizationResult:
    """Return geometry only for complete, version-bound, continuous evidence.

    The source reader's validated dataset is authoritative. Feature order,
    relation membership alone, and geometric connectivity cannot create order
    evidence. Segment joins compare exact oriented endpoints; no snapping,
    interpolation, deduplication of occurrences, or gap filling is performed.

    Stable incident codes (each emitted at most once): missing_order_evidence,
    source_reference_missing, source_hash_mismatch, no_segments,
    duplicate_source_id, invalid_source_id, invalid_reversal, unknown_source_id,
    incomplete_coverage, oneway_conflict, discontinuous_join. Every incident
    blocks candidate geometry. Known oneway=yes/1/true (including JSON true)
    prohibits reversal; oneway=-1 requires it. Exception evidence is not part
    of this contract, so conflicting traversals always require review.

    Malformed evidence containers raise ValueError explicitly. Semantic errors
    retain the supplied occurrence tuple in needs_review. A candidate proves
    historical geometric consistency only, not source reliability, current
    operation, passenger access, official stops, or travel times.
    """
    if evidence is None:
        return NormalizationResult("needs_review", ("missing_order_evidence",), (), None)
    if not isinstance(evidence, OrderEvidence):
        raise ValueError("evidence must be OrderEvidence or None")
    if not isinstance(evidence.occurrences, tuple) or not all(
        isinstance(item, OrderedOccurrence) for item in evidence.occurrences
    ):
        raise ValueError("evidence occurrences must be a tuple of OrderedOccurrence")

    incidents: list[str] = []
    if not isinstance(evidence.source_ref, str) or not evidence.source_ref.strip():
        incidents.append("source_reference_missing")
    if evidence.source_sha256 != dataset.sha256:
        incidents.append("source_hash_mismatch")
    if not dataset.segments:
        incidents.append("no_segments")

    by_id: dict[SourceId, Segment] = {}
    for segment in dataset.segments:
        if segment.source_id in by_id:
            incidents.append("duplicate_source_id")
        by_id[segment.source_id] = segment

    covered: set[SourceId] = set()
    for occurrence in evidence.occurrences:
        source_id = occurrence.source_id
        if isinstance(source_id, bool) or not isinstance(source_id, (str, int)) or source_id == "":
            incidents.append("invalid_source_id")
        elif source_id not in by_id:
            incidents.append("unknown_source_id")
        else:
            covered.add(source_id)
        if type(occurrence.reverse) is not bool:
            incidents.append("invalid_reversal")
    if covered != set(by_id):
        incidents.append("incomplete_coverage")

    if incidents:
        return NormalizationResult(
            "needs_review", tuple(dict.fromkeys(incidents)), evidence.occurrences, None,
        )

    coordinates: list[Coordinate] = []
    for occurrence in evidence.occurrences:
        segment = by_id[occurrence.source_id]
        oneway = segment.tags.get("oneway")
        if isinstance(oneway, str):
            oneway = oneway.strip().lower()
        if (
            (oneway is True or oneway in ("yes", "1", "true")) and occurrence.reverse
        ) or (oneway == "-1" and not occurrence.reverse):
            incidents.append("oneway_conflict")
        oriented = segment.coordinates[::-1] if occurrence.reverse else segment.coordinates
        if coordinates:
            if coordinates[-1] != oriented[0]:
                incidents.append("discontinuous_join")
            coordinates.extend(oriented[1:])
        else:
            coordinates.extend(oriented)

    if incidents:
        return NormalizationResult(
            "needs_review", tuple(dict.fromkeys(incidents)), evidence.occurrences, None,
        )
    return NormalizationResult("candidate", (), evidence.occurrences, tuple(coordinates))
