"""Exercise score correction coverage without rewriting a run receipt."""

import unittest

from build_development_score_index import apply_corrections

ORIGINAL = "original.json"
REPLAY = "replay.json"
SOURCES = {ORIGINAL: "a" * 64, REPLAY: "b" * 64}


def row(model, source=ORIGINAL, *, state="complete", planned=2):
    return {
        "model": model,
        "track": "native",
        "suite": "normal",
        "protocol": "original" if source == ORIGINAL else "saved_answer_replay",
        "state": state,
        "source": source,
        "task_count": 2,
        "planned_answers": planned,
        "judged_answers": None if state == "held" else planned,
        "pass_fraction_of_judged": None if state == "held" else 0.5,
    }


def scope(source=ORIGINAL, *, state="complete", models=("alpha", "beta")):
    return {
        "source": source,
        "source_lf_sha256": SOURCES[source],
        "track": "native",
        "suite": "normal",
        "protocol": "original" if source == ORIGINAL else "saved_answer_replay",
        "state": state,
        "models": list(models),
    }


def notice(disposition, affected, replacement=None):
    return {
        "id": "normal-checker",
        "disposition": disposition,
        "reason": "A reference control exposed a checker defect.",
        "affected": affected,
        "replacement": replacement,
        "evidence": {"source": ORIGINAL, "source_lf_sha256": SOURCES[ORIGINAL]},
    }


class ScoreCorrectionTests(unittest.TestCase):
    def test_withdrawal_preserves_old_rows_and_removes_their_active_scores(self):
        original = [row("alpha"), row("beta")]
        active, historical, notices = apply_corrections(
            original, SOURCES, [notice("withdrawn", scope())]
        )
        self.assertEqual(active, [])
        self.assertEqual([entry["result"] for entry in historical], original)
        self.assertEqual(notices[0]["affected_rows"], 2)
        self.assertEqual(original[0]["state"], "complete")

    def test_partial_selection_from_same_cohort_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "model roster"):
            apply_corrections(
                [row("alpha"), row("beta")],
                SOURCES,
                [notice("withdrawn", scope(models=("alpha",)))],
            )

    def test_supersession_requires_complete_matched_replays_for_every_model(self):
        original = [row("alpha"), row("beta")]
        replacement = [row("alpha", REPLAY), row("beta", REPLAY)]
        correction = notice("superseded", scope(), scope(REPLAY))
        active, historical, _ = apply_corrections(original + replacement, SOURCES, [correction])
        self.assertEqual(active, replacement)
        self.assertEqual([entry["result"] for entry in historical], original)
        with self.assertRaisesRegex(ValueError, "planned answers"):
            apply_corrections(
                original + [row("alpha", REPLAY), row("beta", REPLAY, planned=3)],
                SOURCES,
                [correction],
            )
        partial = [row(model, REPLAY, state="partial") for model in ("alpha", "beta")]
        with self.assertRaisesRegex(ValueError, "complete"):
            apply_corrections(
                original + partial,
                SOURCES,
                [notice("superseded", scope(), scope(REPLAY, state="partial"))],
            )

    def test_held_notice_preserves_the_row_and_checks_evidence_bytes(self):
        original = [row("alpha", state="held"), row("beta", state="held")]
        correction = notice("held", scope(state="held"))
        active, historical, _ = apply_corrections(original, SOURCES, [correction])
        self.assertEqual(active, original)
        self.assertEqual(historical, [])
        with self.assertRaisesRegex(ValueError, "receipt hash"):
            apply_corrections(original, {**SOURCES, ORIGINAL: "c" * 64}, [correction])

    def test_overlapping_corrections_cannot_retire_the_same_score_twice(self):
        original = [row("alpha"), row("beta")]
        first = notice("withdrawn", scope())
        second = {**first, "id": "other-correction"}
        with self.assertRaisesRegex(ValueError, "already corrected"):
            apply_corrections(original, SOURCES, [first, second])

    def test_replacement_cycle_is_rejected(self):
        both = [row(model, source) for source in (ORIGINAL, REPLAY) for model in ("alpha", "beta")]
        a = notice("superseded", scope(), scope(REPLAY))
        b = {**notice("superseded", scope(REPLAY), scope()), "id": "return-to-original"}
        with self.assertRaisesRegex(ValueError, "replacement cycle"):
            apply_corrections(both, SOURCES, [a, b])

    def test_missing_evidence_receipt_is_rejected(self):
        correction = notice("withdrawn", scope())
        correction["evidence"] = {"source": "missing.json", "source_lf_sha256": None}
        with self.assertRaisesRegex(ValueError, "receipt hash"):
            apply_corrections([row("alpha"), row("beta")], SOURCES, [correction])


if __name__ == "__main__":
    unittest.main()
