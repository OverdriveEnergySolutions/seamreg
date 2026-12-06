"""Key-writer leads: every file that writes the same key."""
from __future__ import annotations

from seams.scan import keywriters
from seams.scan.inventory import Inventory


def write(root, files):
    for path, text in files.items():
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(text)


def test_three_writers_of_one_key_in_two_folders_make_one_lead(tmp_path):
    write(tmp_path, {"app/enrich/sub.php": "$row['pay_dates'] = $dates;\n",
                     "app/transform/bill.php": "return ['pay_dates' => $this->dates()];\n",
                     "app/jobs/warn.php": "$data['pay_dates'] = [];\n",
                     "app/http/index.php": "echo $bill['pay_dates'];\n"})  # a reader, not a writer
    leads = [l for l in keywriters.find(Inventory(tmp_path)) if l.extra["key"] == "pay_dates"]
    assert len(leads) == 1 and leads[0].kind == "key-writers"
    assert sorted(p for p, _, _ in leads[0].locs) == ["app/enrich/sub.php", "app/jobs/warn.php", "app/transform/bill.php"]


def test_common_keys_one_folder_and_too_few_writers_make_no_lead(tmp_path):
    write(tmp_path, {**{f"m{i}/a.py": "x = {'name': 1, 'two_writers_only': 2}\n" for i in range(2)},
                     **{f"same/f{i}.py": "x = {'one_folder_key': 1}\n" for i in range(4)},
                     **{f"t{i}/test_a.py": "x = {'only_in_tests': 1}\n" for i in range(4)}})
    keys = {l.extra["key"] for l in keywriters.find(Inventory(tmp_path))}
    assert not keys & {"name", "two_writers_only", "one_folder_key", "only_in_tests"}


def test_the_cap_keeps_large_families_too(monkeypatch):
    # 300 small families and one family of 7 writers: the old cut at the smallest 300 dropped the big one.
    monkeypatch.setattr(keywriters, "PER_BAND", 100)
    monkeypatch.setattr(keywriters, "MAX_LEADS", 300)
    small = [(f"k{i:03d}", [("a", 1)] * 3) for i in range(300)]
    big = ("unique_by", [("b", 1)] * 7)
    kept = keywriters.capped(sorted(small + [big], key=lambda f: (len(f[1]), f[0])))
    assert len(kept) == 300 and big in kept
    assert kept == sorted(kept, key=lambda f: (len(f[1]), f[0]))  # still smallest first


def test_a_band_with_few_families_lends_its_share_to_the_rest(monkeypatch):
    monkeypatch.setattr(keywriters, "PER_BAND", 2)
    monkeypatch.setattr(keywriters, "MAX_LEADS", 6)
    fams = [(f"s{i}", [("a", 1)] * 3) for i in range(6)] + [("mid", [("a", 1)] * 6)]
    kept = [k for k, _ in keywriters.capped(fams)]
    assert kept == ["s0", "s1", "s2", "s3", "s4", "mid"]
