"""Schema dump leads: a committed db/schema.rb or db/structure.sql against its migrations and column lists."""
from __future__ import annotations

from seams.scan import litsets, schemadump
from seams.scan.inventory import Inventory

SCHEMA = '''# This file is auto-generated from the current state of the database. Instead
# of editing this file, please use the migrations feature of Active Record.

ActiveRecord::Schema[8.0].define(version: 2026_06_22_090000) do
  create_table "points", force: :cascade do |t|
    t.integer "battery"
    t.decimal "altitude_decimal", precision: 10, scale: 2
    t.bigint "import_id"
    t.bigint "visit_id"
    t.jsonb "raw_data", default: {}
    t.bigint "country_id"
    t.bigint "user_id"
    t.datetime "created_at", null: false
    t.datetime "updated_at", null: false
  end

  create_table "visits", force: :cascade do |t|
    t.string "name"
    t.bigint "user_id"
    t.datetime "created_at", null: false
    t.datetime "updated_at", null: false
  end

  create_table "tracks", force: :cascade do |t|
    t.bigint "user_id"
    t.datetime "created_at", null: false
    t.datetime "updated_at", null: false
  end
end
'''
SERIALIZER = '''class PointSerializer
  EXCLUDED_ATTRIBUTES = %w[
    created_at updated_at visit_id import_id user_id raw_data
    country_id
  ].freeze
end
'''


def write(root, files):
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)


def test_a_schema_dump_is_read_though_it_says_it_is_generated(tmp_path):
    write(tmp_path, {"db/schema.rb": SCHEMA, "lib/client.rb": "# This file is auto-generated.\nX = 1\n",
                     "db/other_schema.rb": "# This file is auto-generated.\nY = 1\n"})
    inv = Inventory(tmp_path)
    assert inv.dumps == ["db/schema.rb"] and inv.text("db/schema.rb") == SCHEMA
    assert inv.generated == ["db/other_schema.rb", "lib/client.rb"]


def test_a_dump_stays_out_of_the_files_other_detectors_read(tmp_path):
    # Read by every detector, a dump counted as one more file holding each column name, and on one Rails
    # repo that cost 13 shared-ids and 7 flow leads between real copies.
    write(tmp_path, {"db/schema.rb": SCHEMA, "app/a.rb": "seat_class = 1\n", "app/b.rb": "seat_class = 2\n"})
    inv = Inventory(tmp_path)
    assert "db/schema.rb" not in inv.read and sorted(inv.read) == ["app/a.rb", "app/b.rb"]


def test_a_partitioned_table_does_not_swallow_the_next_one():
    sql = ("CREATE TABLE public.events (\n    id bigint NOT NULL,\n    happened_at timestamp\n)\n"
           "PARTITION BY RANGE (happened_at);\n\nCREATE TABLE public.points (\n    id bigint NOT NULL,\n"
           "    lat double precision,\n    lon double precision\n);\n")
    got = schemadump.tables("db/structure.sql", sql)
    assert got["events"][1] == {"id", "happened_at"}
    assert got["points"][1] == {"id", "lat", "lon"}


def test_the_dump_pairs_with_the_newest_migration_and_says_when_they_differ(tmp_path):
    write(tmp_path, {"db/schema.rb": SCHEMA,
                     "db/migrate/20260101000000_create_points.rb": "class CreatePoints; end\n",
                     "db/migrate/20260622090000_add_visits.rb": "class AddVisits; end\n"})
    lead = next(l for l in schemadump.find(Inventory(tmp_path)) if "newest_migration" in l.extra)
    assert lead.kind == "schema-dump"
    assert [p for p, _, _ in lead.locs] == ["db/schema.rb", "db/migrate/20260622090000_add_visits.rb"]
    assert lead.locs[0][1] == 4 and "They differ" not in lead.detail
    write(tmp_path, {"db/migrate/20260815100000_add_check.rb": "class AddCheck; end\n"})
    lead = next(l for l in schemadump.find(Inventory(tmp_path)) if "newest_migration" in l.extra)
    assert lead.extra["newest_migration"] == "20260815100000"
    assert "They differ now: the dump says 20260622090000." in lead.detail


def test_a_structure_sql_dump_gives_its_tables_and_newest_version(tmp_path):
    sql = ('CREATE TABLE public.points (\n    id bigint NOT NULL,\n    import_id bigint,\n    raw_data jsonb,\n'
           '    CONSTRAINT points_pkey PRIMARY KEY (id)\n);\n\nINSERT INTO "schema_migrations" (version) VALUES\n'
           "('20260101000000'),\n('20260622090000');\n")
    write(tmp_path, {"db/structure.sql": sql, "db/migrate/20260622090000_a.rb": "x = 1\n"})
    inv = Inventory(tmp_path)
    assert schemadump.tables("db/structure.sql", sql) == {"points": (1, {"id", "import_id", "raw_data"})}
    lead = next(l for l in schemadump.find(inv) if "newest_migration" in l.extra)
    assert lead.extra["version"] == "20260622090000" and "They differ" not in lead.detail


def test_a_list_of_one_tables_columns_pairs_with_that_table_in_the_dump(tmp_path):
    write(tmp_path, {"db/schema.rb": SCHEMA, "app/serializers/point_serializer.rb": SERIALIZER,
                     "app/views/names.rb": "NAMES = %w[created_at updated_at user_id name]\n"})
    leads = [l for l in schemadump.find(Inventory(tmp_path)) if "table" in l.extra]
    assert len(leads) == 1  # the second list is mostly columns every table has
    lead = leads[0]
    assert lead.extra["table"] == "points"
    assert [p for p, _, _ in lead.locs] == ["app/serializers/point_serializer.rb", "db/schema.rb"]
    assert lead.locs[1][1] == 5  # the create_table line
    assert lead.extra["not_listed"] == ["altitude_decimal", "battery", "id"]


def test_ruby_word_arrays_are_lists(tmp_path):
    other = SERIALIZER.replace("PointSerializer", "Api::PointSerializer").replace("country_id", "country_id id lonlat")
    write(tmp_path, {"app/serializers/point_serializer.rb": SERIALIZER, "app/serializers/api/point_serializer.rb": other,
                     "app/a.rb": "KINDS = %i(walk run ride swim)\nMORE = %W{one two three four}\n"})
    inv = Inventory(tmp_path)
    assert [sorted(items) for _, items in litsets.code_lists("app/a.rb", inv.text("app/a.rb"))] == [
        ["ride", "run", "swim", "walk"], ["four", "one", "three", "two"]]
    pairs = [sorted(p for p, _, _ in l.locs) for l in litsets.find(inv)]
    assert ["app/serializers/api/point_serializer.rb", "app/serializers/point_serializer.rb"] in pairs
    # Only Ruby files: a Python format string is not a word array.
    assert litsets.code_lists("a.py", "x = '%w[a b c d]'") == []


def test_rails_action_lists_are_not_lists(tmp_path):
    # The scaffold default in every controller: each pair of them was a list lead (20 controllers, 190 leads).
    files = {f"app/controllers/thing{i}_controller.rb":
             f"class Thing{i}Controller\n  before_action :set_thing{i}, only: %i[ show edit update destroy ]\n"
             f"  skip_before_action :auth, except: %i[index show export_csv archive]\nend\n" for i in range(5)}
    files["app/models/point.rb"] = "class Point\n  upsert_all(rows, unique_by: %i[lat lon timestamp user_id])\nend\n"
    write(tmp_path, files)
    inv = Inventory(tmp_path)
    assert litsets.code_lists("app/controllers/thing0_controller.rb", inv.text("app/controllers/thing0_controller.rb")) == []
    assert [sorted(i) for _, i in litsets.code_lists("app/models/point.rb", inv.text("app/models/point.rb"))] == [
        ["lat", "lon", "timestamp", "user_id"]]


def test_two_column_lists_in_one_file_make_one_lead_naming_both_tables(tmp_path):
    # The lead check and the baseline key a lead by kind and files, so two leads for one file would be one.
    schema = (SCHEMA.replace('create_table "tracks", force: :cascade do |t|\n',
                             'create_table "tracks", force: :cascade do |t|\n    t.float "distance"\n'
                             '    t.float "duration"\n    t.float "avg_speed"\n    t.string "mode"\n'))
    timeline = ("class Timeline\n  POINT = %w[battery altitude_decimal import_id visit_id raw_data]\n"
                "  TRACK = %w[distance duration avg_speed mode]\nend\n")
    write(tmp_path, {"db/schema.rb": schema, "app/serializers/timeline.rb": timeline})
    leads = [l for l in schemadump.find(Inventory(tmp_path)) if "tables" in l.extra]
    assert len(leads) == 1
    lead = leads[0]
    assert sorted(t["table"] for t in lead.extra["tables"]) == ["points", "tracks"]
    assert lead.locs[0] == ("app/serializers/timeline.rb", 2, None)
    assert [p for p, _, _ in lead.locs[1:]] == ["db/schema.rb", "db/schema.rb"]
    assert "`points`" in lead.detail and "`tracks`" in lead.detail

