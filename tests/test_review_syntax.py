from tools.review_syntax import script_tokens


def test_python_tokens_preserve_source_and_multiline_literals():
    source = 'import numpy as np\ntext = """first\n# still a string"""\nx = 2.5 # comment\nprint("<script>")\n'
    rows = script_tokens(source)
    assert "\n".join("".join(t["text"] for t in row) for row in rows) == source
    assert rows[0][0] == {"kind": "keyword", "text": "import"}
    assert rows[2][0]["kind"] == "string"
    assert {"kind": "comment", "text": "# comment"} in rows[3]
    assert rows[4][0] == {"kind": "builtin", "text": "print"}
    assert any(t["kind"] == "string" and "<script>" in t["text"] for t in rows[4])
