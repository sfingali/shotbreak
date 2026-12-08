"""Tests for FDX and Fade In parsers, breakdown engine, description engine, exports, and web API.

All tests are pure-logic — no live LLM calls, no network.
"""

import importlib
import io
import json
import os
import sys
import tempfile
import zipfile
from pathlib import Path

import pytest
from fadein_parser import parse_fadein_bytes
from fdx_parser import _parse_slugline, parse_fdx

from shotbreak.core import continuity, settings
from shotbreak.core import db as shotbreak_db
from shotbreak.core.fadein_parser import parse_fadein
from shotbreak.core.fdx_parser import parse_fdx as compat_parse_fdx

# ── Fixture ──


@pytest.fixture
def conn():
    """Fresh SQLite connection with schema for each test."""
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    shotbreak_db.close_db()
    c = shotbreak_db.get_db(path)
    yield c
    shotbreak_db.close_db()
    Path(path).unlink(missing_ok=True)


# ── FDX Parser ──


class TestFdxParser:
    def test_empty_fdx(self):
        scenes = parse_fdx('<?xml version="1.0"?><FinalDraft></FinalDraft>')
        assert scenes == []

    def test_single_scene_heading(self):
        fdx = """<?xml version="1.0"?>
<FinalDraft>
  <Content>
    <Paragraph Type="Scene Heading">
      <SceneProperties Length="2/8" Page="1" Number="1"/>
      <Text>INT. KITCHEN - HOUSE - DAY</Text>
    </Paragraph>
  </Content>
</FinalDraft>"""
        scenes = parse_fdx(fdx)
        assert len(scenes) == 1
        assert scenes[0].slugline == "INT. KITCHEN - HOUSE - DAY"
        assert scenes[0].interior_exterior == "INT"
        assert scenes[0].location == "KITCHEN"
        assert scenes[0].set_name == "HOUSE"
        assert scenes[0].time_of_day == "DAY"
        assert scenes[0].scene_number == "1"
        assert scenes[0].page_eighths == 2
        assert compat_parse_fdx(fdx)[0].slugline == "INT. KITCHEN - HOUSE - DAY"

    def test_two_scenes_with_character(self):
        fdx = """<?xml version="1.0"?>
<FinalDraft>
  <Content>
    <Paragraph Type="Scene Heading">
      <SceneProperties Length="1/8" Page="1"/>
      <Text>EXT. STREET - DAY</Text>
    </Paragraph>
    <Paragraph Type="Action">
      <Text>A man walks.</Text>
    </Paragraph>
    <Paragraph Type="Character">
      <Text>ALEX</Text>
    </Paragraph>
    <Paragraph Type="Dialogue">
      <Text>Hello.</Text>
    </Paragraph>
    <Paragraph Type="Scene Heading">
      <SceneProperties Length="2/8" Page="1"/>
      <Text>INT. OFFICE - DAY</Text>
    </Paragraph>
    <Paragraph Type="Action">
      <Text>Papers everywhere.</Text>
    </Paragraph>
  </Content>
</FinalDraft>"""
        scenes = parse_fdx(fdx)
        assert len(scenes) == 2
        assert scenes[0].slugline == "EXT. STREET - DAY"
        assert "ALEX" in scenes[0].characters
        assert "Hello." in scenes[0].body_lines
        assert scenes[1].slugline == "INT. OFFICE - DAY"

    def test_flashback_detection(self):
        fdx = """<?xml version="1.0"?>
<FinalDraft>
  <Content>
    <Paragraph Type="Scene Heading">
      <SceneProperties Length="1/8" Page="1"/>
      <Text>INT. CLASSROOM (FLASHBACK) - DAY</Text>
    </Paragraph>
  </Content>
</FinalDraft>"""
        scenes = parse_fdx(fdx)
        assert scenes[0].narrative_position_hint == "flashback"


class TestFdxSceneNumbers:
    def test_scene_number_on_paragraph(self):
        # Final Draft and Fade In write the number on the Scene Heading
        # <Paragraph>, not on <SceneProperties>.
        fdx = """<?xml version="1.0"?>
<FinalDraft><Content>
  <Paragraph Type="Scene Heading" Number="12A">
    <SceneProperties Length="1/8" Page="1"/><Text>INT. ROOM - DAY</Text>
  </Paragraph>
  <Paragraph Type="Scene Heading" Number="7">
    <SceneProperties Length="1/8" Page="1" Number="99"/><Text>EXT. YARD - NIGHT</Text>
  </Paragraph>
  <Paragraph Type="Scene Heading"><Text>INT. HALL - DAY</Text></Paragraph>
</Content></FinalDraft>"""
        scenes = parse_fdx(fdx)
        assert [(s.scene_number, s.scene_number_source) for s in scenes] == [
            ("12A", "script"),
            ("7", "script"),
            ("3", "auto"),
        ]


class TestFdxSluglineParsing:
    def test_standard_int(self):
        r = _parse_slugline("INT. KITCHEN - HOUSE - DAY")
        assert r["interior_exterior"] == "INT"
        assert r["location"] == "KITCHEN"
        assert r["set_name"] == "HOUSE"
        assert r["time_of_day"] == "DAY"

    def test_ext_no_period(self):
        r = _parse_slugline("EXT STREET - DAY")
        assert r["interior_exterior"] == "EXT"
        assert r["location"] == "STREET"
        assert r["time_of_day"] == "DAY"

    def test_no_time_of_day(self):
        r = _parse_slugline("INT. HALLWAY")
        assert r["interior_exterior"] == "INT"
        assert r["location"] == "HALLWAY"
        assert r["time_of_day"] == ""

    def test_time_with_parenthetical(self):
        r = _parse_slugline("INT. OFFICE (FLASHBACK) - DAY")
        assert r["interior_exterior"] == "INT"
        assert r["time_of_day"] == "DAY"


# ── Fade In Parser ──


def _make_fadein_zip_bytes(document_xml: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("document.xml", document_xml.encode("utf-8"))
    return buf.getvalue()


class TestFadeinParser:
    def test_empty(self):
        scenes = parse_fadein('<document type="Fade In Pro"></document>')
        assert scenes == []

    def test_single_scene(self):
        xml = """<?xml version="1.0"?>
<document type="Fade In Pro" version="1">
  <content>
    <paragraph type="scene heading" number="1">
      <text>INT. BAR - NIGHT</text>
    </paragraph>
    <paragraph type="action">
      <text>Smoke curls upward.</text>
    </paragraph>
    <paragraph type="character">
      <text>RICK</text>
    </paragraph>
    <paragraph type="dialogue">
      <text>Of all the gin joints.</text>
    </paragraph>
  </content>
</document>"""
        scenes = parse_fadein(xml)
        assert len(scenes) == 1
        assert scenes[0].slugline == "INT. BAR - NIGHT"
        assert scenes[0].scene_number == "1"
        assert "RICK" in scenes[0].characters
        assert "Smoke curls upward." in scenes[0].body_lines

    def test_two_scenes(self):
        xml = """<?xml version="1.0"?>
<document type="Fade In Pro" version="1">
  <content>
    <paragraph type="scene heading" number="1">
      <text>INT. HOUSE - DAY</text>
    </paragraph>
    <paragraph type="action"><text>A.</text></paragraph>
    <paragraph type="scene heading" number="2">
      <text>EXT. GARDEN - DAY</text>
    </paragraph>
    <paragraph type="action"><text>B.</text></paragraph>
  </content>
</document>"""
        scenes = parse_fadein(xml)
        assert len(scenes) == 2
        assert scenes[0].slugline == "INT. HOUSE - DAY"
        assert scenes[1].slugline == "EXT. GARDEN - DAY"

    def test_osf_zip_bytes(self):
        doc_xml = """<?xml version="1.0" encoding="UTF-8"?>
<document type="Open Screenplay Format document" version="40">
  <paragraphs>
    <para number="10"><style basestylename="Scene Heading"/><text>INT. </text><text revision="1">DINER</text><text> - NIGHT</text></para>
    <para><style basestylename="Action"/><text>Rain streaks the glass.</text></para>
    <para><style basestylename="Character"/><text>MARA</text></para>
    <para><style basestylename="Dialogue"/><text>Coffee, black.</text></para>
  </paragraphs>
</document>"""
        scenes = parse_fadein_bytes(_make_fadein_zip_bytes(doc_xml))
        assert len(scenes) == 1
        assert scenes[0].scene_number == "10"
        assert scenes[0].slugline == "INT. DINER - NIGHT"
        assert scenes[0].characters == ["MARA"]


# ── Fountain Parser Fixes ──


class TestFountainParserEdgeCases:
    def test_all_caps_action_not_misclassified_as_character(self):
        from shotbreak.core.fountain_parser import _is_character_cue, parse_fountain

        assert not _is_character_cue("BANG BANG BANG.")
        assert not _is_character_cue("STOP!")

        script = """INT. ALLEY - NIGHT #1#

BANG BANG BANG.

THE END

ALEX
Run!"""
        scenes = parse_fountain(script)
        assert len(scenes) == 1
        assert scenes[0].characters == ["ALEX"]

    def test_single_line_boneyard_stripped(self):
        from shotbreak.core.fountain_parser import parse_fountain

        script = """INT. ROOM - DAY #1#

/* secret note */
Ben enters."""
        scenes = parse_fountain(script)
        assert len(scenes) == 1
        body = "\n".join(scenes[0].body_lines)
        assert "secret note" not in body
        assert "Ben enters." in body


# ── Service-level integration (the production paths) ──


class TestServiceIntegration:
    def test_import_fdx_via_service(self, tmp_path):
        pytest.importorskip("fdx_parser")
        from shotbreak.core import service

        shotbreak_db.close_db()
        fdx_path = tmp_path / "service_import.fdx"
        fdx_path.write_text(
            """<?xml version="1.0"?>
<FinalDraft>
  <Content>
    <Paragraph Type="Scene Heading">
      <SceneProperties Length="2/8" Page="1" Number="1"/>
      <Text>INT. KITCHEN - HOUSE - DAY</Text>
    </Paragraph>
    <Paragraph Type="Action"><Text>Ben enters.</Text></Paragraph>
    <Paragraph Type="Character"><Text>ALEX</Text></Paragraph>
    <Paragraph Type="Dialogue"><Text>Hello.</Text></Paragraph>
    <Paragraph Type="Scene Heading">
      <SceneProperties Length="1/8" Page="2" Number="2"/>
      <Text>EXT. STREET - NIGHT</Text>
    </Paragraph>
    <Paragraph Type="Action"><Text>He leaves.</Text></Paragraph>
  </Content>
</FinalDraft>""",
            encoding="utf-8",
        )

        result = service.import_script(
            fdx_path, project_name="fdx-service", data_dir=tmp_path
        )

        assert result["script_format"] == "fdx"
        assert result["scene_count"] == 2
        assert result["characters_found"] == 1

        conn = shotbreak_db.get_db(tmp_path / "shotbreak.db")
        scenes = conn.execute(
            "SELECT scene_number, is_montage, has_dual_dialogue "
            "FROM scene WHERE project_id = ? ORDER BY story_order",
            (result["project_id"],),
        ).fetchall()
        assert [s["scene_number"] for s in scenes] == ["1", "2"]
        assert all(s["is_montage"] == 0 for s in scenes)
        assert all(s["has_dual_dialogue"] == 0 for s in scenes)
        shotbreak_db.close_db()

    def test_import_fadein_zip_via_service(self, tmp_path):
        pytest.importorskip("fadein_parser")
        from shotbreak.core import service

        shotbreak_db.close_db()
        fadein_path = tmp_path / "archive_script.fadein"
        doc_xml = """<?xml version="1.0" encoding="UTF-8"?>
<document type="Open Screenplay Format document" version="40">
  <paragraphs>
    <para number="1"><style basestylename="Scene Heading"/><text>INT. </text><text>STUDIO</text><text> - DAY</text></para>
    <para><style basestylename="Action"/><text>Lights flicker on.</text></para>
    <para><style basestylename="Character"/><text>ELENA</text></para>
    <para><style basestylename="Dialogue"/><text>Rolling.</text></para>
    <para number="2"><style basestylename="Scene Heading"/><text>EXT. ROOFTOP - NIGHT</text></para>
    <para><style basestylename="Action"/><text>Wind howls.</text></para>
  </paragraphs>
</document>"""
        fadein_path.write_bytes(_make_fadein_zip_bytes(doc_xml))

        result = service.import_script(
            fadein_path, project_name="fadein-zip-service", data_dir=tmp_path
        )

        assert result["script_format"] == "fadein"
        assert result["scene_count"] == 2
        assert result["characters_found"] == 1

        conn = shotbreak_db.get_db(tmp_path / "shotbreak.db")
        scenes = conn.execute(
            "SELECT scene_number, slugline FROM scene WHERE project_id = ? ORDER BY story_order",
            (result["project_id"],),
        ).fetchall()
        assert [(s["scene_number"], s["slugline"]) for s in scenes] == [
            ("1", "INT. STUDIO - DAY"),
            ("2", "EXT. ROOFTOP - NIGHT"),
        ]
        sv = conn.execute(
            "SELECT raw_text FROM script_version WHERE project_id = ?",
            (result["project_id"],),
        ).fetchone()
        assert "INT." in sv["raw_text"]
        shotbreak_db.close_db()

    def test_export_sex_via_service_preserves_category_flags(self, tmp_path):
        pytest.importorskip("pyoms")
        from pyoms.sex_parser import parse_sex

        from shotbreak.core import service
        from shotbreak.core.mms_export import ExperimentalFormatError

        shotbreak_db.close_db()
        conn = shotbreak_db.get_db(tmp_path / "shotbreak.db")
        conn.execute("INSERT INTO project (id, name) VALUES (1, 'sex-service')")
        conn.execute(
            "INSERT INTO scene "
            "(id, project_id, scene_number, slugline, interior_exterior, location, "
            "time_of_day, page_count_eighths, raw_body, synopsis) "
            "VALUES (1, 1, '1', 'INT. ROOM - DAY', 'INT', 'ROOM', 'DAY', 2, '', 'A key meeting.')"
        )
        conn.execute(
            "INSERT INTO element (id, project_id, name, category, element_type) "
            "VALUES (1, 1, 'Ben', 'cast', 'character')"
        )
        conn.execute(
            "INSERT INTO element (id, project_id, name, category, element_type) "
            "VALUES (2, 1, 'Wallet', 'props', 'practical')"
        )
        conn.execute(
            "INSERT INTO element (id, project_id, name, category, element_type) "
            "VALUES (3, 1, 'RainFX', 'vfx', 'vfx')"
        )
        conn.execute("INSERT INTO scene_element (scene_id, element_id) VALUES (1, 1)")
        conn.execute("INSERT INTO scene_element (scene_id, element_id) VALUES (1, 2)")
        conn.execute("INSERT INTO scene_element (scene_id, element_id) VALUES (1, 3)")
        conn.commit()

        result = service.export_mms(1, "sex", data_dir=tmp_path)

        assert result["bytes"].startswith(b"SSI*")
        assert b"Ben" in result["bytes"]
        assert b"Wallet" in result["bytes"]

        parsed = parse_sex(result["bytes"])
        assert parsed.categories[:23][0] == "Cast Members"
        assert parsed.categories[23] == "Synopsis"
        assert len(parsed.scenes) == 1
        assert parsed.scenes[0].synopsis == "A key meeting."
        elem_cats = {
            e.name: parsed.categories[e.category_flag]
            for e in parsed.scenes[0].elements
        }
        assert elem_cats["Ben"] == "Cast Members"
        assert elem_cats["Wallet"] == "Props"
        assert elem_cats["RainFX"] == "Visual Effects"

        with pytest.raises(ExperimentalFormatError):
            service.export_mms(1, "sex", data_dir=tmp_path, strict=True)

        shotbreak_db.close_db()


# ── Breakdown Engine (schema validation, element creation) ──


class TestBreakdownEngine:
    def test_get_or_create_element_idempotent(self, conn):
        from shotbreak.core.breakdown_engine import get_or_create_element

        conn.execute("INSERT INTO project (id, name) VALUES (1, 'test')")

        eid1 = get_or_create_element(conn, 1, "props", "Baseball Bat", "practical")
        eid2 = get_or_create_element(conn, 1, "props", "Baseball Bat", "practical")
        assert eid1 == eid2
        assert eid1 > 0

    def test_get_or_create_different_case_creates_new(self, conn):
        from shotbreak.core.breakdown_engine import get_or_create_element

        conn.execute("INSERT INTO project (id, name) VALUES (1, 'test')")

        eid1 = get_or_create_element(conn, 1, "props", "Baseball Bat", "practical")
        eid2 = get_or_create_element(conn, 1, "props", "baseball bat", "practical")
        assert eid1 != eid2

    def test_categories_constant_exists(self):
        from shotbreak.core.breakdown_engine import CATEGORIES

        assert isinstance(CATEGORIES, list)
        assert "cast" in CATEGORIES
        assert "props" in CATEGORIES
        assert "wardrobe" in CATEGORIES
        assert len(CATEGORIES) == 18


# ── Description Engine (settings cascade, versioning, story_order) ──


class TestDescriptionEngine:
    def test_bible_build_verifies_element_exists(self, conn):
        from shotbreak.core.description_engine import build_character_bible

        conn.execute("INSERT INTO project (id, name) VALUES (1, 'test')")
        conn.commit()

        # build_character_bible should raise when element doesn't exist
        with pytest.raises(ValueError):
            build_character_bible(conn, {}, 1, 999, "deepseek")

    def test_settings_cascade_global_to_location(self, conn):
        conn.execute("INSERT INTO project (id, name) VALUES (1, 'test')")
        settings.upsert_setting(conn, 1, "global", "", "season", "Winter")
        settings.upsert_setting(conn, 1, "location", "CABIN", "mood", "Cozy")

        effective = settings.get_effective_settings(conn, 1, location="CABIN")
        assert effective["season"] == "Winter"
        assert effective["mood"] == "Cozy"

    def test_settings_location_overrides_global(self, conn):
        conn.execute("INSERT INTO project (id, name) VALUES (1, 'test')")
        settings.upsert_setting(conn, 1, "global", "", "lighting", "Bright")
        settings.upsert_setting(conn, 1, "location", "BASEMENT", "lighting", "Dark")

        effective = settings.get_effective_settings(conn, 1, location="BASEMENT")
        assert effective["lighting"] == "Dark"

    def test_bible_version_increments_and_links_settings(self, conn, monkeypatch):
        from shotbreak.core import description_engine
        from shotbreak.core.llm import provider as llm_provider

        conn.execute("INSERT INTO project (id, name) VALUES (1, 'test')")
        conn.execute("INSERT INTO story_thread (id, project_id, label, is_primary) VALUES (1, 1, 'present', 1)")
        conn.execute(
            "INSERT INTO scene (id, project_id, scene_number, slugline, location, raw_body, story_order, story_thread_id) "
            "VALUES (1, 1, '1', 'INT. CABIN - DAY', 'CABIN', 'Ben enters.', 1, 1)"
        )
        conn.execute("INSERT INTO element (id, project_id, name, category, element_type) VALUES (1, 1, 'Ben', 'cast', 'character')")
        conn.execute("INSERT INTO scene_element (scene_id, element_id) VALUES (1, 1)")
        conn.commit()

        settings.upsert_setting(conn, 1, "location", "CABIN", "mood", "Bleak")

        fake_bible = json.dumps({
            "immutable": {"build": "lean"},
            "mutable_baseline": {"default_wardrobe": "coat"},
            "unspecified_fields": [],
            "era_candidates": [],
            "confidence": 0.9,
        })
        monkeypatch.setattr(
            llm_provider,
            "complete",
            lambda *args, **kwargs: llm_provider.LLMResponse(text=fake_bible, input_tokens=10, output_tokens=5, model="mock", provider="mock", latency_ms=1),
        )

        r1 = description_engine.build_character_bible(conn, {"providers": {"mock": {"model": "mock"}}}, 1, 1, "mock")
        r2 = description_engine.build_character_bible(conn, {"providers": {"mock": {"model": "mock"}}}, 1, 1, "mock")

        rows = conn.execute(
            "SELECT id, version, is_current FROM physical_description WHERE element_id=1 AND scene_id IS NULL ORDER BY id"
        ).fetchall()
        assert [(r["id"], r["version"], r["is_current"]) for r in rows] == [
            (r1["bible_id"], 1, 0),
            (r2["bible_id"], 2, 1),
        ]

        # Setting dependency was wired via link_setting_to_child; updating setting marks current bible stale
        settings.upsert_setting(conn, 1, "location", "CABIN", "mood", "Warm")
        stale = settings.list_stale(conn, 1)
        assert any(s["target_type"] == "bible" and s["target_id"] == r2["bible_id"] for s in stale)

    def test_render_scene_descriptions_orders_previous_state_by_story_order(self, conn, monkeypatch):
        from shotbreak.core import description_engine
        from shotbreak.core.llm import provider as llm_provider

        conn.execute("INSERT INTO project (id, name) VALUES (1, 'test')")
        conn.execute("INSERT INTO story_thread (id, project_id, label, is_primary) VALUES (1, 1, 'present', 1)")
        # Deliberately reverse scene.id vs story_order: id=2 is story_order=1, id=1 is story_order=2
        conn.execute(
            "INSERT INTO scene (id, project_id, scene_number, slugline, location, raw_body, story_order, story_thread_id) "
            "VALUES (1, 1, '2', 'INT. ROOM - NIGHT', 'ROOM', 'Second in story.', 2, 1)"
        )
        conn.execute(
            "INSERT INTO scene (id, project_id, scene_number, slugline, location, raw_body, story_order, story_thread_id) "
            "VALUES (2, 1, '1', 'EXT. YARD - DAY', 'YARD', 'First in story.', 1, 1)"
        )
        conn.execute("INSERT INTO element (id, project_id, name, category, element_type) VALUES (1, 1, 'Ben', 'cast', 'character')")
        conn.execute("INSERT INTO scene_element (scene_id, element_id) VALUES (1, 1)")
        conn.execute("INSERT INTO scene_element (scene_id, element_id) VALUES (2, 1)")
        conn.execute(
            "INSERT INTO physical_description (id, element_id, scene_id, description_type, content, version, is_current) "
            "VALUES (10, 1, NULL, 'bible', ?, 1, 1)",
            ('{"immutable":{}}',),
        )
        conn.commit()

        settings.upsert_setting(conn, 1, "global", "", "season", "Winter")

        captured_users: list[str] = []

        def fake_complete(config, provider, system, user, **kwargs):
            captured_users.append(user)
            if "First in story." in user:
                payload = {
                    "visible_this_scene": {"clothing": "muddy boots"},
                    "scene_context": {"lighting": "overcast"},
                    "continuity_changes": [],
                    "new_continuity_state": {"boots": "muddy"},
                    "inference_tier": "explicit",
                }
            else:
                payload = {
                    "visible_this_scene": {"clothing": "same muddy boots"},
                    "scene_context": {"lighting": "lamp"},
                    "continuity_changes": [],
                    "new_continuity_state": {"boots": "muddy"},
                    "inference_tier": "explicit",
                }
            return llm_provider.LLMResponse(text=json.dumps(payload), input_tokens=10, output_tokens=5, model="mock", provider="mock", latency_ms=1)

        monkeypatch.setattr(llm_provider, "complete", fake_complete)

        res = description_engine.render_scene_descriptions(
            conn, {"providers": {"mock": {"model": "mock"}}}, 1, 1, "mock"
        )
        assert res["scenes_rendered"] == 2
        assert len(captured_users) == 2
        assert "First in story." in captured_users[0]
        assert "Second in story." in captured_users[1]
        assert '"boots": "muddy"' in captured_users[1]

        # Updating global setting marks scene descriptions stale via link_setting_to_child
        settings.upsert_setting(conn, 1, "global", "", "season", "Summer")
        stale = settings.list_stale(conn, 1)
        assert len(stale) >= 2


# ── Exports ──


class TestExports:
    def setup_project(self, conn):
        conn.execute("INSERT INTO project (id, name) VALUES (1, 'test')")
        conn.execute("INSERT INTO scene (id, project_id, scene_number, slugline, interior_exterior, location, time_of_day, raw_body, page_count_eighths) VALUES (1,1,'1','INT. ROOM - DAY','INT','ROOM','DAY','Hello world',2)")
        conn.execute("INSERT INTO scene (id, project_id, scene_number, slugline, interior_exterior, location, time_of_day, raw_body, page_count_eighths) VALUES (2,1,'2','EXT. STREET - NIGHT','EXT','STREET','NIGHT','Goodbye',1)")
        conn.execute("INSERT INTO element (id, project_id, name, category, element_type) VALUES (1,1,'Ben','cast','character')")
        conn.execute("INSERT INTO element (id, project_id, name, category, element_type) VALUES (2,1,'Baseball Bat','props','practical')")
        conn.commit()

    def test_fdx_export_produces_xml(self, conn):
        from shotbreak.core.exporters import export_fdx

        self.setup_project(conn)
        result = export_fdx(conn, 1)
        assert b"<FinalDraft" in result
        assert b"INT. ROOM - DAY" in result

    def test_fadein_export_produces_xml(self, conn):
        from shotbreak.core.exporters import export_fadein

        self.setup_project(conn)
        result = export_fadein(conn, 1)
        assert b"Fade In Pro" in result
        assert b"INT. ROOM - DAY" in result

    def test_csv_export_has_scenes_and_elements(self, conn):
        from shotbreak.core.exporters import export_csv

        self.setup_project(conn)
        scenes_csv, elements_csv = export_csv(conn, 1)
        assert b"scene_number" in scenes_csv
        assert b"INT. ROOM" in scenes_csv
        assert b"name" in elements_csv
        assert b"Ben" in elements_csv

    def test_sex_export_has_header(self, conn):
        from shotbreak.core.mms_export import export_sex

        self.setup_project(conn)
        result_bytes, _warnings = export_sex(conn, 1)
        assert b"SSI*" in result_bytes
        assert b"ROOM" in result_bytes  # location field, null-separated

    def test_exporters_lazy_reportlab_import(self, conn, monkeypatch):
        from shotbreak.core import exporters

        self.setup_project(conn)
        # Simulate missing reportlab package
        for name in list(sys.modules):
            if name == "reportlab" or name.startswith("reportlab."):
                monkeypatch.delitem(sys.modules, name, raising=False)
        monkeypatch.setitem(sys.modules, "reportlab", None)

        reloaded = importlib.reload(exporters)
        assert b"<FinalDraft" in reloaded.export_fdx(conn, 1)
        assert b"Fade In Pro" in reloaded.export_fadein(conn, 1)
        scenes_csv, _ = reloaded.export_csv(conn, 1)
        assert b"scene_number" in scenes_csv

        with pytest.raises(ImportError, match=r"shotbreak\[pdf\]"):
            reloaded.export_pdf(conn, 1)


# ── Continuity (already tested in test_continuity.py, add edge case) ──


class TestContinuityEdgeCases:
    def test_single_time_jump(self, conn):
        conn.execute("INSERT INTO project (id, name) VALUES (1, 'test')")
        conn.execute("INSERT INTO story_thread (id, project_id, label, is_primary) VALUES (1,1,'present',1)")
        conn.execute("INSERT INTO element (id, project_id, name, category, element_type) VALUES (1,1,'Ben','cast','character')")
        conn.execute("INSERT INTO scene (id, project_id, scene_number, slugline, raw_body, story_order, story_thread_id, story_date_marker) VALUES (1,1,'1','INT. ROOM - DAY','',1,1,'PRESENT')")
        conn.execute("INSERT INTO scene (id, project_id, scene_number, slugline, raw_body, story_order, story_thread_id, story_date_marker) VALUES (2,1,'2','INT. ROOM - DAY','',2,1,'TEN YEARS LATER')")
        conn.execute("INSERT INTO scene_element (scene_id, element_id) VALUES (1,1)")
        conn.execute("INSERT INTO scene_element (scene_id, element_id) VALUES (2,1)")
        conn.commit()

        walks = continuity.walk_element_continuity(conn, element_id=1)
        assert len(walks) == 1
        states = walks[0].states
        assert len(states) == 2
        assert not states[0]["is_checkpoint"]
        assert states[1]["is_checkpoint"]


# ── Web API (integration) ──

try:
    from fastapi.testclient import TestClient

    from shotbreak.web import server as web_server
    from shotbreak.web.server import app

    HAS_FASTAPI = True
except ModuleNotFoundError:
    HAS_FASTAPI = False


@pytest.mark.skipif(not HAS_FASTAPI, reason="fastapi not installed in test venv")
class TestWebApi:
    def test_index_returns_html(self):
        client = TestClient(app)
        response = client.get("/")
        assert response.status_code == 200
        assert "Shotbreak" in response.text

    def test_list_projects(self):
        client = TestClient(app)
        response = client.get("/api/projects")
        assert response.status_code == 200
        data = response.json()
        assert isinstance(data, list)

    def test_config_routes(self):
        client = TestClient(app)
        response = client.get("/api/config")
        assert response.status_code == 200
        assert "yaml" in response.json()

    def test_providers_route(self):
        client = TestClient(app)
        response = client.get("/api/providers")
        assert response.status_code == 200
        data = response.json()
        assert "providers" in data
        assert "default" in data

    def test_require_api_key_enforced_across_api_routes(self, tmp_path, monkeypatch):
        shotbreak_db.close_db()
        monkeypatch.setattr(web_server, "DATA_DIR", tmp_path)
        monkeypatch.setattr(web_server, "EXPORTS_DIR", tmp_path / "exports")
        monkeypatch.setattr(web_server, "API_KEY", "secret-token")

        client = TestClient(app)
        for method, path in [
            ("GET", "/api/projects"),
            ("GET", "/api/providers"),
            ("GET", "/api/config"),
            ("POST", "/api/projects/1/export"),
        ]:
            if method == "GET":
                resp = client.get(path)
                bad = client.get(path, headers={"X-API-Key": "wrong"})
            else:
                resp = client.post(path, json={"format": "fdx"})
                bad = client.post(path, json={"format": "fdx"}, headers={"X-API-Key": "wrong"})
            assert resp.status_code == 401
            assert bad.status_code == 401

        ok = client.get("/api/projects", headers={"X-API-Key": "secret-token"})
        assert ok.status_code == 200

        # Non-loopback rejected with 403 when API_KEY is unset
        monkeypatch.setattr(web_server, "API_KEY", "")
        monkeypatch.delenv("SHOTBREAK_API_KEY", raising=False)
        remote_client = TestClient(app, client=("198.51.100.10", 54321))
        assert remote_client.get("/api/projects").status_code == 403
        shotbreak_db.close_db()

    def test_api_export_strict_experimental_returns_400(self, tmp_path, monkeypatch):
        shotbreak_db.close_db()
        monkeypatch.setattr(web_server, "DATA_DIR", tmp_path)
        monkeypatch.setattr(web_server, "EXPORTS_DIR", tmp_path / "exports")
        conn = shotbreak_db.get_db(tmp_path / "shotbreak.db")
        conn.execute("INSERT INTO project (id, name) VALUES (1, 'strict-test')")
        conn.commit()

        client = TestClient(app)
        resp = client.post("/api/projects/1/export", json={"format": "sex", "strict": True})
        assert resp.status_code == 400
        assert "strict-mms" in resp.json()["detail"]
        shotbreak_db.close_db()

    def test_api_import_invalid_utf8_returns_400(self, tmp_path, monkeypatch):
        shotbreak_db.close_db()
        monkeypatch.setattr(web_server, "DATA_DIR", tmp_path)
        monkeypatch.setattr(web_server, "EXPORTS_DIR", tmp_path / "exports")

        client = TestClient(app)
        resp = client.post(
            "/api/projects",
            files={"file": ("broken.fountain", b"\xff\xfe\x00\x80", "application/octet-stream")},
        )
        assert resp.status_code == 400
        shotbreak_db.close_db()


    def test_import_fadein_skips_omitted_scenes(self, tmp_path):
        import zipfile

        from shotbreak.core import service

        shotbreak_db.close_db()
        doc = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<document type="Open Screenplay Format document" version="30">'
            "<paragraphs>"
            '<para number="1"><style basestyle="Scene Heading"/><text>INT. OFFICE - DAY</text></para>'
            '<para><style basestyle="Action"/><text>Alex works.</text></para>'
            '<para number="2" omitted="1"><style basestyle="Scene Heading"/>'
            "<text>EXT. STREET - NIGHT</text></para>"
            '<para number="3"><style basestyle="Scene Heading"/><text>OMITTED</text></para>'
            "</paragraphs></document>"
        )
        fadein_path = tmp_path / "draft.fadein"
        with zipfile.ZipFile(fadein_path, "w") as zf:
            zf.writestr("document.xml", doc)

        res = service.import_script(fadein_path, data_dir=tmp_path)
        assert res["scene_count"] == 1
        assert res["omitted_skipped"] == 2
        shotbreak_db.close_db()
