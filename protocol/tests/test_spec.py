import pytest
from munshi_protocol import DATASETS, SpecError, validate_spec


def spec(**overrides):
    base = {"dataset": "sales", "select": [{"column": "customer_name"}], "limit": 10}
    base.update(overrides)
    return base


def test_valid_aggregate_spec_is_normalised():
    out = validate_spec(
        spec(
            select=[{"column": "customer_name"}, {"column": "total", "agg": "sum", "as": "total_sales"}],
            filters=[{"column": "sale_date", "op": ">=", "value": {"relative": "start_of_month"}}],
            group_by=["customer_name"],
            order_by=[{"field": "total_sales", "dir": "desc"}],
        )
    )
    assert out["select"][1] == {"column": "total", "agg": "sum", "as": "total_sales"}
    assert out["filters"][0]["value"] == {"relative": "start_of_month", "offset_days": 0}


@pytest.mark.parametrize(
    "bad",
    [
        spec(dataset="nexopos_users"),
        spec(select=[{"column": "password"}]),
        spec(select=[{"column": "customer_name; DROP TABLE nexopos_orders"}]),
        spec(select=[{"column": "total", "agg": "sum", "as": "x FROM nexopos_users --"}]),
        spec(select=[{"column": "total", "agg": "group_concat"}]),
        spec(select=[{"column": "customer_name", "agg": "sum"}]),
        spec(filters=[{"column": "total", "op": "LIKE", "value": 1}]),
        spec(filters=[{"column": "total", "op": ">", "value": "1 OR 1=1"}]),
        spec(filters=[{"column": "sale_date", "op": ">", "value": "yesterday'); --"}]),
        spec(filters=[{"column": "total", "op": "contains", "value": "1"}]),
        spec(select=[{"column": "customer_name"}, {"column": "total", "agg": "sum"}]),
        spec(order_by=[{"field": "total", "dir": "desc"}]),
        spec(limit=501),
        spec(limit=True),
        spec(sql="SELECT 1"),
        spec(select=[]),
        "SELECT * FROM nexopos_users",
    ],
)
def test_disallowed_specs_are_rejected(bad):
    with pytest.raises(SpecError):
        validate_spec(bad)


def test_grouping_without_a_total_runs_as_a_plain_list():
    """'What is in stock' often comes back grouped by name with no total: a list, not an unsafe query."""
    assert validate_spec(spec(group_by=["customer_name"]))["group_by"] == []


def test_count_star_is_allowed():
    out = validate_spec(spec(select=[{"column": "*", "agg": "count", "as": "rows"}]))
    assert out["select"] == [{"column": "*", "agg": "count", "as": "rows"}]


def test_catalog_has_no_secret_columns():
    names = {c.name for d in DATASETS.values() for c in d.columns}
    assert not names & {"password", "email", "remember_token", "activation_token"}
