"""Identity linking never merges different people and records why a row was not linked."""

import pandas as pd

from valyou.ingest.linking import build_alias_table, link_raptor, link_salaries
from valyou.ingest.normalize import name_key


def _box(rows):
    return pd.DataFrame(rows, columns=["person_id", "person_name", "season_id", "team_name", "minutes"])


def _sal(rows):
    df = pd.DataFrame(rows, columns=["player_name", "team_label", "season_id", "amount"])
    df["name_key"] = df.player_name.map(name_key)
    return df


def test_name_key_folds_accents_and_keeps_suffixes():
    assert name_key("Nikola Jokić") == "nikola jokic"
    assert name_key("Gary Payton II") != name_key("Gary Payton")
    assert name_key("Gary Payton II", drop_suffix=True) == name_key("Gary Payton")


def test_same_name_same_season_is_split_by_team_or_quarantined():
    aliases = build_alias_table(
        _box(
            [
                (1, "Chris Hollow", "2015-16", "Herons", 1500.0),
                (2, "Chris Hollow", "2015-16", "Rapids", 800.0),
            ]
        )
    )
    res = link_salaries(
        _sal(
            [
                ("Chris Hollow", "Harbor City Herons", "2015-16", 5e6),
                ("Chris Hollow", "Somewhere Else", "2015-16", 1e6),
            ]
        ),
        aliases,
    )
    assert res.links.set_index("row_index").person_id.to_dict() == {0: 1}
    assert [q["reason"] for q in res.quarantine] == ["salary_unmatched"]


def test_suffix_fallback_only_when_unique():
    aliases = build_alias_table(_box([(5, "Marcus Vale Jr.", "2015-16", "Herons", 900.0)]))
    res = link_salaries(_sal([("Marcus Vale", "Harbor City Herons", "2015-16", 2e6)]), aliases)
    assert res.links.person_id.tolist() == [5]
    assert res.links.method.iloc[0].startswith("name_nosuffix")


def test_unknown_names_are_quarantined_not_guessed():
    aliases = build_alias_table(_box([(5, "Marcus Vale", "2015-16", "Herons", 900.0)]))
    res = link_salaries(_sal([("Totally Different", "Harbor City Herons", "2015-16", 2e6)]), aliases)
    assert res.links.empty
    assert res.quarantine[0]["reason"] == "salary_unmatched"


def test_rating_conflict_is_quarantined():
    aliases = build_alias_table(
        _box(
            [
                (1, "Sam Doe", "2015-16", "Herons", 1000.0),
                (2, "Sam Doe", "2016-17", "Rapids", 1000.0),
            ]
        )
    )
    raptor = pd.DataFrame(
        {
            "bbref_id": ["doesa01", "doesa01"],
            "player_name": ["Sam Doe"] * 2,
            "season_id": ["2015-16", "2016-17"],
            "minutes": [1000.0, 1000.0],
        }
    )
    raptor["name_key"] = raptor.player_name.map(name_key)
    res = link_raptor(raptor, aliases)
    assert res.links.empty
    assert res.quarantine[0]["reason"] == "identity_conflict"


def test_demo_ingestion_links_every_real_salary_row(demo, db):
    from sqlalchemy import func, select

    from valyou.db import models as m

    reasons = dict(
        db.execute(select(m.ValidationIssue.reason, func.count()).group_by(m.ValidationIssue.reason)).all()
    )
    # Only the deliberately messy rows are quarantined: one unknown name per salary season and the conflicting duplicate.
    assert reasons.get("salary_unmatched") == 10
    assert reasons.get("salary_conflicting_duplicate") == 2
    assert "identity_conflict" not in reasons
    methods = {r for (r,) in db.execute(select(m.SalaryRecord.link_method).distinct())}
    assert any(x.startswith("name_nosuffix") for x in methods)
    assert (
        db.execute(
            select(func.count()).select_from(m.Player).where(m.Player.is_synthetic.is_(False))
        ).scalar_one()
        == 0
    )
