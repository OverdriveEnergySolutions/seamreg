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
    assert "db/schema.rb" in inv.read
    assert inv.generated == ["db/other_schema.rb", "lib/client.rb"]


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
