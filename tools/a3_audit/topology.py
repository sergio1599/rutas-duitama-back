"""Audit the exact explicit vertex graph without reconstructing a route."""

from .models import (
    Coordinate,
    DuplicateGeometry,
    DuplicateId,
    SourceDataset,
    SourceId,
    TopologyComponent,
    TopologyReport,
)


def analyze_topology(dataset: SourceDataset) -> TopologyReport:
    """Return a deterministic report over validated source segment occurrences.

    Consecutive distinct coordinates form undirected edges. Every explicit
    vertex, including interior vertices, participates; crossings without a
    shared explicit vertex never create a connection. No snapping, interpolation,
    connectors, direction, traversal order or stops are inferred. Source points,
    tags and geometries remain untouched.

    This graph is provisional: segments carry coordinates rather than OSM node
    IDs, so shared coordinates alone cannot establish real road connectivity.
    Layer, bridge and tunnel evidence may change a later node-based assessment.

    Observation codes: coordinate_topology_provisional, missing_osm_node_ids,
    layer_bridge_review_required (grade-related tags present),
    disconnected_components, branch_vertices_require_review, duplicate_ids,
    duplicate_geometries, closed_segments_require_traversal_evidence and
    zero_length_edges. Closed polygonal loops have degree two and no endpoints;
    a closed segment retracing the same edge still has graph endpoints. Repeated
    edge occurrences are retained by source index, but do not fabricate branches.
    """
    neighbors: dict[Coordinate, set[Coordinate]] = {}
    vertex_segments: dict[Coordinate, set[int]] = {}
    ids: dict[SourceId, list[int]] = {}
    geometries: dict[tuple[Coordinate, ...], list[int]] = {}
    observations = {"coordinate_topology_provisional", "missing_osm_node_ids"}

    for index, segment in enumerate(dataset.segments):
        coordinates = segment.coordinates
        ids.setdefault(segment.source_id, []).append(index)
        # Reversal is geometrically equivalent; no rotation or densification.
        geometry = min(coordinates, coordinates[::-1])
        geometries.setdefault(geometry, []).append(index)
        for vertex in coordinates:
            neighbors.setdefault(vertex, set())
            vertex_segments.setdefault(vertex, set()).add(index)
        for left, right in zip(coordinates, coordinates[1:]):
            if left == right:
                observations.add("zero_length_edges")
                continue
            neighbors[left].add(right)
            neighbors[right].add(left)
        if coordinates[0] == coordinates[-1]:
            observations.add("closed_segments_require_traversal_evidence")
        if any(key in segment.tags for key in ("layer", "bridge", "tunnel")):
            observations.add("layer_bridge_review_required")

    vertices = tuple(sorted(neighbors))
    endpoints = tuple(vertex for vertex in vertices if len(neighbors[vertex]) == 1)
    branches = tuple(vertex for vertex in vertices if len(neighbors[vertex]) > 2)
    components: list[TopologyComponent] = []
    visited: set[Coordinate] = set()
    for root in vertices:
        if root in visited:
            continue
        pending = [root]
        component_vertices: set[Coordinate] = set()
        segment_indices: set[int] = set()
        visited.add(root)
        while pending:
            vertex = pending.pop()
            component_vertices.add(vertex)
            segment_indices.update(vertex_segments[vertex])
            for neighbor in neighbors[vertex]:
                if neighbor not in visited:
                    visited.add(neighbor)
                    pending.append(neighbor)
        indices = tuple(sorted(segment_indices))
        components.append(TopologyComponent(
            vertices=tuple(sorted(component_vertices)),
            segment_indices=indices,
            segment_ids=tuple(dataset.segments[i].source_id for i in indices),
        ))

    # Strings and integer IDs remain distinct and sort without mixed-type errors.
    duplicate_ids = tuple(
        DuplicateId(source_id, tuple(ids[source_id]))
        for source_id in sorted(ids, key=lambda value: (type(value).__name__, value))
        if len(ids[source_id]) > 1
    )
    duplicate_geometries = tuple(
        DuplicateGeometry(
            coordinates=geometry,
            segment_indices=tuple(geometries[geometry]),
            segment_ids=tuple(dataset.segments[i].source_id for i in geometries[geometry]),
        )
        for geometry in sorted(geometries)
        if len(geometries[geometry]) > 1
    )
    if len(components) > 1:
        observations.add("disconnected_components")
    if branches:
        observations.add("branch_vertices_require_review")
    if duplicate_ids:
        observations.add("duplicate_ids")
    if duplicate_geometries:
        observations.add("duplicate_geometries")

    return TopologyReport(
        components=tuple(components),
        vertices=vertices,
        endpoints=endpoints,
        branch_vertices=branches,
        duplicate_ids=duplicate_ids,
        duplicate_geometries=duplicate_geometries,
        observations=tuple(sorted(observations)),
    )
