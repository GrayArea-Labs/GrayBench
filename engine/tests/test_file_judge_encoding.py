from test_file_judge import task

from graybench.file_judge import QpyFileJudge
from graybench.judgment_evidence import completion_binding

IMAGE = "sha256:" + "a" * 64


def test_unencodable_answers_are_candidate_errors_with_a_bound_digest():
    """A lone surrogate inside an extractable answer used to raise before judging."""
    completion = "```python\ndef create_binary_serialization():\n    return '\ud800'\n```\n"
    result = QpyFileJudge(image=IMAGE, docker="graybench-no-such-docker").evaluate(
        task(), completion
    )
    assert result.outcome == "candidate_error"
    assert result.evidence["phase"] == "extraction"
    assert result.evidence["detail"] == "Response is not UTF-8 encodable"
    binding = completion_binding(completion)
    assert binding["completion_digest_encoding"] == "utf-8-surrogatepass"
    assert result.evidence["completion_sha256"] == binding["completion_sha256"]
    assert result.evidence["completion_digest_encoding"] == "utf-8-surrogatepass"
    assert "completion_encoding" not in result.evidence
