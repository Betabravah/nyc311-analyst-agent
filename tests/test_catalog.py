from analyst_agent.retrieval import tokenize


def test_tables_and_columns_are_documented(catalog):
    assert set(catalog.tables) == {
        "dim_agency", "dim_borough", "dim_complaint_type", "dim_date", "fct_service_requests"
    }
    described = catalog.describe_table("fct_service_requests")
    columns = {c["name"]: c for c in described["columns"]}
    assert columns["resolution_hours"]["description"], "descriptions come from the dbt YAML"
    assert columns["channel"]["values"] == ["ONLINE", "PHONE"], "low-cardinality values are listed"
    assert "values" not in columns["request_id"]


def test_staging_tables_are_not_in_the_catalog(catalog):
    assert not any("secret" in name for name in catalog.tables)


def test_tokenizer_handles_plurals_and_identifiers():
    assert tokenize("Noise complaints in fct_service_requests") == ["noise", "complaint", "fct", "service", "request"]


def test_glossary_search_finds_the_right_definition(catalog):
    expectations = {
        "what counts as a noise complaint": "Noise complaints",
        "requests per capita by borough": "Per-capita rate",
        "how is closure rate calculated": "Closure rate",
        "typical time to resolve": "Resolution time",
        "night-time requests": "Night-time",
        "how to break ties in a top 5": "Rankings and ties",
        "open requests backlog": "Closed and open requests",
        "digital share": "Digital channels",
    }
    for query, title in expectations.items():
        titles = [hit["title"] for hit in catalog.search(query, k=3)]
        assert title in titles, f"{query!r} returned {titles}"


def test_schema_prompt_lists_every_table(catalog):
    prompt = catalog.schema_prompt()
    for table in catalog.tables:
        assert f"analytics.{table}" in prompt
