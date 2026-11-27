"""Without installed template parser packages the result must say the parser is missing, never an empty success."""
import shutil

import pytest

from akatikito import markup_navigation
from akatikito.syntax_index import symbols

VUE = '<template><div>{{ msg }}</div></template>\n<script setup>function greet(){ return 1; }</script>\n'


@pytest.mark.skipif(shutil.which("node") is None, reason="needs Node.js to run the parser bridge")
@pytest.mark.parametrize("suffix,source", [(".vue", VUE), (".svelte", "<script>function add(){}</script>\n")])
def test_missing_template_packages_report_missing_parser(tmp_path, monkeypatch, suffix, source):
    bridge = tmp_path / "parse.mjs"
    shutil.copyfile(markup_navigation.BRIDGE, bridge)
    monkeypatch.setattr(markup_navigation, "BRIDGE", bridge)

    result = symbols(source + "<!-- " + str(tmp_path) + " -->\n", suffix)

    assert result.get("missing_parser") is True
    assert "parser" in result["notice"]
