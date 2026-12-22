"""Explicit fixed evaluation recipes; no implicit fallback to a different oracle."""

from typing import Literal, get_args

from graybench.backend_profile_revisions import (
    BACKEND_PROFILE_RETURN_POLICIES,
    BACKEND_RECIPES,
    BackendProfileJudge,
)
from graybench.bb84_batch_revision import BB84BatchJudge
from graybench.bb84_revision import BB84Judge
from graybench.bell_revision import BellStatevectorJudge
from graybench.bell_visualization_revisions import (
    VISUAL_FIGURE_RETURN_POLICIES,
    VISUAL_RECIPES,
    BellVisualizationJudge,
)
from graybench.bitwise_gate_revisions import BITWISE_RECIPES, BitwiseGateJudge
from graybench.bloch_coverage_revisions import BLOCH_RECIPES, BlochCoverageJudge
from graybench.circuit_artifact_revisions import ARTIFACT_RECIPES, CircuitArtifactJudge
from graybench.circuit_generation_revisions import GENERATION_RECIPES, CircuitGenerationJudge
from graybench.circuit_inspection_revisions import INSPECTION_RECIPES, CircuitInspectionJudge
from graybench.circuit_representation_revisions import (
    REPRESENTATION_RECIPES,
    CircuitRepresentationJudge,
)
from graybench.circuit_sequence_revisions import SEQUENCE_RECIPES, CircuitSequenceJudge
from graybench.circuit_synthesis_revisions import SYNTHESIS_RECIPES, CircuitSynthesisJudge
from graybench.conditional_preparation_revisions import BRANCH_RECIPES, BranchPreparationJudge
from graybench.controlled_basis_revisions import CONTROLLED_BASIS_RECIPES, ControlledBasisJudge
from graybench.dynamic_measurement_revisions import (
    DYNAMIC_MEASUREMENT_RECIPES,
    DynamicMeasurementJudge,
)
from graybench.file_evidence import FILE_RECIPES
from graybench.file_judge import QpyFileJudge
from graybench.fixed_gate_revisions import FIXED_GATE_RECIPES, FixedGateJudge
from graybench.gate_semantics import GateSemanticsJudge
from graybench.graph_limits import DENSE_GRAPH_OUTPUT_BYTES
from graybench.matrix_semantics import (
    CLIFFORD_LIST_RECIPE,
    CLIFFORD_LIST_RECIPE_V3,
    DENSE_GRAPH_RECIPES,
    DENSE_QFT_RECIPE,
    MCY_RECIPE,
    ROUTING_RECIPE,
    CircuitMatrixJudge,
)
from graybench.measured_protocol_revisions import MEASURED_RECIPES, MeasuredProtocolJudge
from graybench.oracle_fourier_revisions import ALGORITHM_RECIPES, OracleFourierJudge
from graybench.oracle_review import (
    BARRIER_GRAPH_RECIPE,
    BarrierInputStateJudge,
    BarrierMetricsJudge,
    CircuitSizeJudge,
    PauliAnticommutatorJudge,
)
from graybench.quantum_output_revisions import (
    BASIS_RECIPE,
    QUANTUM_OUTPUT_RECIPES,
    QuantumOutputJudge,
)
from graybench.rotation_revisions import ROTATION_RECIPES, RotationJudge
from graybench.seeded_count_revisions import SEEDED_COUNT_RECIPES, SeededCountJudge
from graybench.task6_revision import TRACK as TASK6_TRACK
from graybench.task6_revision import BasisPreparationJudge
from graybench.task11_revision import StatevectorActionJudge
from graybench.task12_revision import BellOperatorJudge
from graybench.task14_revision import BellSamplingRequestJudge
from graybench.task41_revision import PauliSubsystemJudge
from graybench.task50_revision import RemoveInstructionJudge
from graybench.task66_revision import WMeasurementJudge
from graybench.task108_revision import CHOI_RECIPES, ChoiValuesJudge
from graybench.task117_revision import UnitaryBasisJudge
from graybench.task149_revision import MostCommonBitstringJudge
from graybench.task150_revision import TRACK as TASK150_TRACK
from graybench.task150_revision import TRACK_V2 as TASK150_TRACK_V2
from graybench.task150_revision import ConditionalLoopJudge
from graybench.transform_revisions import TRANSFORM_RECIPES, TransformJudge
from graybench.transpilation_revisions import (
    BACKEND_RANKING_RETURN_POLICIES,
    TRANSPILATION_RECIPES,
    TranspilationJudge,
)
from graybench.trusted_sampling_revisions import SAMPLING_RECIPES, TrustedSamplingJudge
from graybench.uniform_batch_revisions import UNIFORM_BATCH_RECIPES, UniformBatchJudge
from graybench.upstream import UpstreamJudge

GRAPH_RETURN_POLICIES = {
    **BACKEND_RANKING_RETURN_POLICIES,
    **VISUAL_FIGURE_RETURN_POLICIES,
    **BACKEND_PROFILE_RETURN_POLICIES,
}

EvaluationRecipe = Literal[
    "upstream",
    "upstream-graph-v4",
    "upstream-graph-delta-v1",
    "qhe0-size-domain-v1",
    "qhe6-basis-preparation-graph-v1",
    "qhe2-bell-statevector-v1",
    "qhe4-matrix-unitary-graph-v1",
    "qhe7-symbolic-rx-graph-v1",
    "qhe8-bound-rx-graph-v1",
    "qhe13-u-action-graph-v1",
    "qhe38-controlled-rotation-graph-v1",
    "qhe44-tensor-action-graph-v1",
    "qhe69-controlled-s-sequence-graph-v1",
    "qhe70-fredkin-sequence-graph-v1",
    "qhe71-controlled-root-x-sequence-graph-v1",
    "qhe87-delay-sequence-graph-v1",
    "qhe130-inverse-action-graph-v1",
    "qhe74-split-barriers-graph-v1",
    "qhe79-count-instructions-graph-v1",
    "qhe80-count-gates-graph-v1",
    "qhe95-remove-barriers-graph-v1",
    "qhe99-remove-unbound-gates-graph-v1",
    "qhe5-basis-index-one-graph-v1",
    "qhe39-uniform-statevector-values-v1",
    "qhe42-pauli-combination-values-v1",
    "qhe83-bell-density-concurrence-values-v1",
    "qhe92-bell-stabilizer-values-v1",
    "qhe105-dihedral-action-values-v1",
    "qhe106-composed-dihedral-action-values-v1",
    "qhe107-scalar-composition-values-v1",
    "qhe23-constant-oracle-graph-v1",
    "qhe24-oracle-classification-graph-v1",
    "qhe36-bv-oracle-action-graph-v1",
    "qhe65-forward-qft-basis-graph-v1",
    "qhe65-forward-qft-basis-graph-v2",
    "qhe78-swapless-inverse-qft-graph-v1",
    "qhe52-superdense-protocol-graph-v1",
    "qhe64-simon-period-distribution-graph-v1",
    "qhe67-chsh-measurement-graph-v1",
    "qhe91-bell-measurement-instruction-graph-v1",
    "qhe37-trusted-bv-sampling-graph-v1",
    "qhe75-trusted-shot-bools-graph-v1",
    "qhe3-ghz-raster-graph-v1",
    "qhe81-qasm2-bell-conversion-graph-v1",
    "qhe10-xx-level-one-basis-graph-v1",
    "qhe17-exact-unrolled-basis-graph-v1",
    "qhe84-controlled-unitary-action-graph-v1",
    "qhe89-two-control-h-action-graph-v1",
    "qhe90-disjoint-control-composite-graph-v1",
    "qhe118-c3sx-placement-action-graph-v1",
    "qhe1-trusted-bell-counts-graph-v1",
    "qhe15-trusted-belem-counts-graph-v1",
    "qhe31-trusted-seeded-bell-counts-graph-v1",
    "qhe33-trusted-seeded-circuit-batch-graph-v1",
    "qhe40-trusted-vector-counts-graph-v1",
    "qhe96-trusted-kyoto-counts-graph-v1",
    "qhe45-seeded-clifford-tableau-graph-v1",
    "qhe46-seeded-linear-map-graph-v1",
    "qhe93-seeded-clifford-action-graph-v1",
    "qhe127-measured-seeded-circuit-graph-v1",
    "qhe34-trusted-algiers-bell-batch-graph-v1",
    "qhe47-trusted-coin-flips-graph-v1",
    "qhe48-trusted-random-bytes-graph-v1",
    "qhe132-trusted-manila-batches-graph-v1",
    "qhe51-teleportation-channel-graph-v1",
    "qhe61-measurement-registers-graph-v1",
    "qhe72-conditional-gate-truth-table-graph-v1",
    "qhe73-x-basis-measurement-graph-v1",
    "qhe88-conditional-measurement-graph-v1",
    "qhe88-conditional-measurement-graph-v2",
    "qhe26-bell-wire-dag-graph-v1",
    "qhe9-efficient-su2-layers-graph-v1",
    "qhe77-distribution-state-graph-v1",
    "qhe86-linear-block-action-graph-v1",
    "qhe112-ordered-pauli-evolution-graph-v1",
    "qhe112-ordered-pauli-evolution-graph-v2",
    "qhe119-ripple-carry-action-graph-v1",
    "qhe126-phase-fidelity-graph-v1",
    "qhe103-fake-operation-catalog-graph-v1",
    "qhe103-fake-operation-catalog-graph-v2",
    "qhe114-directed-coupling-map-graph-v1",
    "qhe115-target-placements-graph-v1",
    "qhe124-cairo-noise-channels-graph-v1",
    "qhe131-fake-backend-info-graph-v1",
    "qhe131-fake-backend-info-graph-v2",
    "qhe135-readout-probabilities-graph-v1",
    "qhe28-bell-basis-histogram-graph-v1",
    "qhe29-athens-layout-figure-graph-v1",
    "qhe29-athens-layout-figure-graph-v2",
    "qhe29-athens-layout-figure-graph-v3",
    "qhe30-bell-density-city-graph-v1",
    "qhe32-bell-observable-vector-graph-v1",
    "qhe123-calibration-error-map-graph-v1",
    "qhe16-cairo-physical-compilation-graph-v1",
    "qhe18-sydney-ghz-readout-graph-v1",
    "qhe19-toronto-ghz-compilation-graph-v1",
    "qhe21-oslo-dense-bell-graph-v1",
    "qhe22-auckland-alap-schedule-graph-v1",
    "qhe22-auckland-alap-schedule-graph-v2",
    "qhe25-lookahead-logical-routing-graph-v1",
    "qhe102-verified-backend-instruction-ranking-graph-v1",
    "qhe104-verified-backend-qft-cost-graph-v1",
    "qhe35-seeded-auckland-estimation-graph-v1",
    "qhe49-interferometer-operator-graph-v1",
    "qhe68-repeated-observation-probability-graph-v1",
    "qhe68-repeated-observation-probability-graph-v2",
    "qhe76-hxh-wire-rewrite-graph-v1",
    "qhe100-clifford-t-approximation-graph-v1",
    "qhe101-kyoto-stabilizer-state-graph-v1",
    "qhe27-hadamard-append-dag-graph-v1",
    "qhe85-qasm2-export-graph-v1",
    "qhe94-qasm3-export-graph-v1",
    "task82-file-semantic-v1",
    "task82-file-semantic-v2",
    "task82-file-semantic-v3",
    "qhe141-pauli-group-anticommutator-v1",
    "qhe113-barrier-metrics-v1",
    "qhe113-barrier-metrics-graph-v2",
    "qhe116-evolution-semantics-v1",
    "qhe120-diagonal-semantics-v1",
    "qhe121-conditional-correction-graph-v1",
    "qhe128-parity-preparation-graph-v1",
    "qhe63-explicit-bases-v1",
    "qhe63-explicit-bases-v2",
    "qhe149-most-common-bitstring-v1",
    "qhe150-conditional-loop-graph-v1",
    "qhe150-conditional-loop-graph-v2",
    "qhe50-remove-position-graph-v1",
    "qhe53-reversible-xor-graph-v1",
    "qhe54-reversible-and-graph-v1",
    "qhe55-reversible-or-graph-v1",
    "qhe56-reversible-not-graph-v1",
    "qhe57-swap-cx-graph-v1",
    "qhe58-ch-cx-ry-graph-v1",
    "qhe59-cz-cx-h-graph-v1",
    "qhe60-cy-one-cx-graph-v1",
    "qhe108-choi-values-graph-v1",
    "qhe108-choi-values-graph-v2",
    "qhe108-choi-values-graph-v3",
    "qhe108-choi-values-graph-v4",
    "qhe109-equator-coverage-graph-v1",
    "qhe109-equator-coverage-values-v1",
    "qhe110-clifford-list-graph-v2",
    "qhe110-clifford-list-graph-v3",
    "qhe111-bloch-sphere-coverage-graph-v1",
    "qhe111-bloch-sphere-coverage-values-v1",
    "qhe111-bloch-sphere-coverage-values-v2",
    "qhe117-unitary-basis-graph-v1",
    "qhe117-unitary-basis-graph-v2",
    "qhe117-unitary-basis-graph-v3",
    "qhe116-evolution-graph-v2",
    "qhe120-diagonal-graph-v2",
    "qhe125-gate-action-graph-v1",
    "qhe145-inverse-qft-graph-v1",
    "qhe145-inverse-qft-wide-graph-v2",
    "qhe147-controlled-y-graph-v1",
    "qhe148-logical-routing-graph-v1",
    "qhe11-statevector-action-graph-v1",
    "qhe11-statevector-action-graph-v2",
    "qhe12-explicit-bell-operator-values-v1",
    "qhe12-explicit-bell-operator-values-v2",
    "qhe14-bell-sampling-request-graph-v1",
    "qhe14-bell-sampling-request-graph-v2",
    "qhe41-explicit-pauli-subsystems-values-v1",
    "qhe66-symmetric-w-measurement-graph-v1",
]
RECIPES = get_args(EvaluationRecipe)


def recipe_output_limit(recipe):
    """Freeze the same recipe default during planning and reconstruction."""
    if recipe in DENSE_GRAPH_RECIPES:
        return DENSE_GRAPH_OUTPUT_BYTES
    return (
        16 * 1024 * 1024
        if recipe
        in {
            *BRANCH_RECIPES,
            *SAMPLING_RECIPES,
            *SEEDED_COUNT_RECIPES,
            *UNIFORM_BATCH_RECIPES,
            *DYNAMIC_MEASUREMENT_RECIPES,
            *REPRESENTATION_RECIPES,
            *SYNTHESIS_RECIPES,
            *BACKEND_RECIPES,
            *VISUAL_RECIPES,
            *TRANSPILATION_RECIPES,
            *TRANSFORM_RECIPES,
            *ARTIFACT_RECIPES,
            "qhe63-explicit-bases-v2",
            TASK6_TRACK,
            BASIS_RECIPE,
            TASK150_TRACK,
            TASK150_TRACK_V2,
            *CHOI_RECIPES,
            "qhe117-unitary-basis-graph-v1",
            "qhe117-unitary-basis-graph-v2",
            "qhe117-unitary-basis-graph-v3",
            "qhe116-evolution-graph-v2",
            "qhe120-diagonal-graph-v2",
            "qhe125-gate-action-graph-v1",
            "qhe145-inverse-qft-graph-v1",
            MCY_RECIPE,
            ROUTING_RECIPE,
            "qhe11-statevector-action-graph-v1",
            "qhe11-statevector-action-graph-v2",
            "qhe66-symmetric-w-measurement-graph-v1",
            "qhe14-bell-sampling-request-graph-v1",
            "qhe14-bell-sampling-request-graph-v2",
        }
        else 1024 * 1024
    )


class RevisionJudge:
    track = "strengthened"

    def __init__(self, recipe, inner, image):
        self.recipe, self.inner, self.image = recipe, inner, image

    def revise(self, task):
        if self.recipe in (
            *BITWISE_RECIPES,
            *BLOCH_RECIPES,
            *BRANCH_RECIPES,
            *FIXED_GATE_RECIPES,
            *ROTATION_RECIPES,
            *SEQUENCE_RECIPES,
            *INSPECTION_RECIPES,
            *QUANTUM_OUTPUT_RECIPES,
            *ALGORITHM_RECIPES,
            *MEASURED_RECIPES,
            *CONTROLLED_BASIS_RECIPES,
            *SEEDED_COUNT_RECIPES,
            *GENERATION_RECIPES,
            *UNIFORM_BATCH_RECIPES,
            *DYNAMIC_MEASUREMENT_RECIPES,
            *REPRESENTATION_RECIPES,
            *SYNTHESIS_RECIPES,
            *BACKEND_RECIPES,
            *VISUAL_RECIPES,
            *TRANSPILATION_RECIPES,
            *TRANSFORM_RECIPES,
            *ARTIFACT_RECIPES,
            *SAMPLING_RECIPES,
            "qhe141-pauli-group-anticommutator-v1",
            "qhe113-barrier-metrics-v1",
            BARRIER_GRAPH_RECIPE,
            "qhe116-evolution-semantics-v1",
            "qhe120-diagonal-semantics-v1",
            "qhe63-explicit-bases-v1",
            "qhe63-explicit-bases-v2",
            "qhe2-bell-statevector-v1",
            TASK6_TRACK,
            "qhe149-most-common-bitstring-v1",
            TASK150_TRACK,
            TASK150_TRACK_V2,
            CLIFFORD_LIST_RECIPE,
            CLIFFORD_LIST_RECIPE_V3,
            "qhe50-remove-position-graph-v1",
            *CHOI_RECIPES,
            "qhe117-unitary-basis-graph-v1",
            "qhe117-unitary-basis-graph-v2",
            "qhe117-unitary-basis-graph-v3",
            "qhe116-evolution-graph-v2",
            "qhe120-diagonal-graph-v2",
            "qhe125-gate-action-graph-v1",
            "qhe145-inverse-qft-graph-v1",
            DENSE_QFT_RECIPE,
            MCY_RECIPE,
            ROUTING_RECIPE,
            "qhe11-statevector-action-graph-v1",
            "qhe11-statevector-action-graph-v2",
            "qhe12-explicit-bell-operator-values-v1",
            "qhe12-explicit-bell-operator-values-v2",
            "qhe14-bell-sampling-request-graph-v1",
            "qhe14-bell-sampling-request-graph-v2",
            "qhe41-explicit-pauli-subsystems-values-v1",
            "qhe66-symmetric-w-measurement-graph-v1",
        ):
            return self.inner.revise(task)
        self.inner.configuration(task)  # Reject unsupported families before freezing requests.
        return task

    def configuration(self, task):
        return self.inner.configuration(task)

    def evaluate(self, task, completion):
        return self.inner.evaluate(task, completion)


def recipe_judge(recipe, *, parser_timeout=30, parser_image=None, **kwargs):
    kwargs.setdefault("timeout", 120.0)
    return_policy = kwargs.get("graph_call_return_policy")
    if return_policy is not None and GRAPH_RETURN_POLICIES.get(recipe) != return_policy:
        raise ValueError("Recipe does not support the graph return contract")
    if parser_image is not None and recipe not in FILE_RECIPES:
        raise ValueError("parser_image is only valid for task 82 file recipes")
    if recipe in ("upstream-graph-v4", "upstream-graph-delta-v1"):
        if kwargs.pop("protocol", 4) != 4:
            raise ValueError("Graph recipe cannot select another protocol")
        transport = "delta-v1" if recipe == "upstream-graph-delta-v1" else "snapshot-v1"
        if kwargs.pop("graph_transport", transport) != transport:
            raise ValueError("Graph recipe cannot select another transport")
        return UpstreamJudge(protocol=4, graph_transport=transport, **kwargs)
    if recipe == "upstream":
        return UpstreamJudge(**kwargs)
    if recipe == "qhe0-size-domain-v1":
        inner = CircuitSizeJudge(**kwargs)
    elif recipe == TASK6_TRACK:
        inner = BasisPreparationJudge(**kwargs)
    elif recipe == "qhe2-bell-statevector-v1":
        inner = BellStatevectorJudge(**kwargs)
    elif recipe == "qhe141-pauli-group-anticommutator-v1":
        inner = PauliAnticommutatorJudge(**kwargs)
    elif recipe == "qhe113-barrier-metrics-v1":
        inner = BarrierMetricsJudge(**kwargs)
    elif recipe == BARRIER_GRAPH_RECIPE:
        inner = BarrierInputStateJudge(**kwargs)
    elif recipe in ("qhe116-evolution-semantics-v1", "qhe120-diagonal-semantics-v1"):
        inner = GateSemanticsJudge(recipe, **kwargs)
    elif recipe in (
        "qhe116-evolution-graph-v2",
        "qhe120-diagonal-graph-v2",
        "qhe125-gate-action-graph-v1",
        CLIFFORD_LIST_RECIPE,
        CLIFFORD_LIST_RECIPE_V3,
        "qhe145-inverse-qft-graph-v1",
        DENSE_QFT_RECIPE,
        MCY_RECIPE,
        ROUTING_RECIPE,
    ):
        inner = CircuitMatrixJudge(recipe, **kwargs)
    elif recipe == "qhe63-explicit-bases-v1":
        inner = BB84Judge(**kwargs)
    elif recipe == "qhe63-explicit-bases-v2":
        inner = BB84BatchJudge(**kwargs)
    elif recipe == "qhe149-most-common-bitstring-v1":
        inner = MostCommonBitstringJudge(**kwargs)
    elif recipe in (TASK150_TRACK, TASK150_TRACK_V2):
        inner = ConditionalLoopJudge(track=recipe, **kwargs)
    elif recipe in BRANCH_RECIPES:
        inner = BranchPreparationJudge(recipe, **kwargs)
    elif recipe in BLOCH_RECIPES:
        inner = BlochCoverageJudge(recipe, **kwargs)
    elif recipe in FIXED_GATE_RECIPES:
        inner = FixedGateJudge(recipe, **kwargs)
    elif recipe in ROTATION_RECIPES:
        inner = RotationJudge(recipe, **kwargs)
    elif recipe in SEQUENCE_RECIPES:
        inner = CircuitSequenceJudge(recipe, **kwargs)
    elif recipe in INSPECTION_RECIPES:
        inner = CircuitInspectionJudge(recipe, **kwargs)
    elif recipe in QUANTUM_OUTPUT_RECIPES:
        inner = QuantumOutputJudge(recipe, **kwargs)
    elif recipe in ALGORITHM_RECIPES:
        inner = OracleFourierJudge(recipe, **kwargs)
    elif recipe in MEASURED_RECIPES:
        inner = MeasuredProtocolJudge(recipe, **kwargs)
    elif recipe in SAMPLING_RECIPES:
        inner = TrustedSamplingJudge(recipe, **kwargs)
    elif recipe in ARTIFACT_RECIPES:
        inner = CircuitArtifactJudge(recipe, **kwargs)
    elif recipe in CONTROLLED_BASIS_RECIPES:
        inner = ControlledBasisJudge(recipe, **kwargs)
    elif recipe in SEEDED_COUNT_RECIPES:
        inner = SeededCountJudge(recipe, **kwargs)
    elif recipe in GENERATION_RECIPES:
        inner = CircuitGenerationJudge(recipe, **kwargs)
    elif recipe in UNIFORM_BATCH_RECIPES:
        inner = UniformBatchJudge(recipe, **kwargs)
    elif recipe in DYNAMIC_MEASUREMENT_RECIPES:
        inner = DynamicMeasurementJudge(recipe, **kwargs)
    elif recipe in REPRESENTATION_RECIPES:
        inner = CircuitRepresentationJudge(recipe, **kwargs)
    elif recipe in SYNTHESIS_RECIPES:
        inner = CircuitSynthesisJudge(recipe, **kwargs)
    elif recipe in BACKEND_RECIPES:
        inner = BackendProfileJudge(recipe, **kwargs)
    elif recipe in VISUAL_RECIPES:
        inner = BellVisualizationJudge(recipe, **kwargs)
    elif recipe in TRANSPILATION_RECIPES:
        inner = TranspilationJudge(recipe, **kwargs)
    elif recipe in TRANSFORM_RECIPES:
        inner = TransformJudge(recipe, **kwargs)
    elif recipe in BITWISE_RECIPES:
        inner = BitwiseGateJudge(recipe, **kwargs)
    elif recipe == "qhe50-remove-position-graph-v1":
        inner = RemoveInstructionJudge(**kwargs)
    elif recipe in ("qhe11-statevector-action-graph-v1", "qhe11-statevector-action-graph-v2"):
        inner = StatevectorActionJudge(track=recipe, **kwargs)
    elif recipe in (
        "qhe12-explicit-bell-operator-values-v1",
        "qhe12-explicit-bell-operator-values-v2",
    ):
        inner = BellOperatorJudge(track=recipe, **kwargs)
    elif recipe in ("qhe14-bell-sampling-request-graph-v1", "qhe14-bell-sampling-request-graph-v2"):
        inner = BellSamplingRequestJudge(track=recipe, **kwargs)
    elif recipe == "qhe41-explicit-pauli-subsystems-values-v1":
        inner = PauliSubsystemJudge(**kwargs)
    elif recipe == "qhe66-symmetric-w-measurement-graph-v1":
        inner = WMeasurementJudge(**kwargs)
    elif recipe in CHOI_RECIPES:
        inner = ChoiValuesJudge(track=recipe, **kwargs)
    elif recipe in (
        "qhe117-unitary-basis-graph-v1",
        "qhe117-unitary-basis-graph-v2",
        "qhe117-unitary-basis-graph-v3",
    ):
        inner = UnitaryBasisJudge(track=recipe, **kwargs)
    elif recipe in FILE_RECIPES:
        inner = QpyFileJudge(
            track=recipe, parser_timeout=parser_timeout, parser_image=parser_image, **kwargs
        )
    else:
        raise ValueError("Unknown evaluation recipe")
    return RevisionJudge(recipe, inner, kwargs["image"])


def revised_tasks(tasks, judge):
    revise = getattr(judge, "revise", None)
    return tuple(revise(task) for task in tasks) if revise is not None else tasks
