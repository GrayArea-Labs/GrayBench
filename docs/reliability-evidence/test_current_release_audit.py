from current_release_audit import expected_body


def test_raw_ollama_release_audit_preserves_literal_prompt():
    prompt = "def rotate(circuit):\n    "
    assert expected_body("ollama-completion", "fixture", prompt) == {
        "model": "fixture",
        "prompt": prompt,
        "raw": True,
        "stream": False,
    }
