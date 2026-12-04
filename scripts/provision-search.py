"""Provision the Anuvadh demo's structured policy search and import its fixtures."""
import argparse
import json
from pathlib import Path

from google.api_core.exceptions import NotFound
from google.cloud import discoveryengine_v1 as search


def provision(project: str) -> None:
    parent = f"projects/{project}/locations/global/collections/default_collection"
    store_id = "anuvadh-policies"
    engine_id = "anuvadh-policy-search"
    store_name = f"{parent}/dataStores/{store_id}"
    engine_name = f"{parent}/engines/{engine_id}"
    stores = search.DataStoreServiceClient()
    engines = search.EngineServiceClient()
    documents = search.DocumentServiceClient()

    try:
        stores.get_data_store(name=store_name)
    except NotFound:
        operation = stores.create_data_store(
            parent=parent,
            data_store_id=store_id,
            data_store=search.DataStore(
                display_name="Anuvadh QuickBite policies",
                industry_vertical=search.IndustryVertical.GENERIC,
                solution_types=[search.SolutionType.SOLUTION_TYPE_SEARCH],
                content_config=search.DataStore.ContentConfig.NO_CONTENT,
            ),
        )
        operation.result(timeout=240)
        print("Created policy data store.", flush=True)

    schema = {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "properties": {
            "title": {"type": "string", "searchable": True, "retrievable": True},
            "section": {"type": "string", "retrievable": True},
            "body": {"type": "string", "searchable": True, "retrievable": True},
            "keywords": {"type": "string", "searchable": True},
        },
    }
    schemas = search.SchemaServiceClient()
    schemas.update_schema(request=search.UpdateSchemaRequest(schema=search.Schema(
        name=f"{store_name}/schemas/default_schema",
        json_schema=json.dumps(schema),
    ))).result(timeout=240)
    print("Updated policy search schema.", flush=True)

    try:
        engines.get_engine(name=engine_name)
    except NotFound:
        operation = engines.create_engine(
            parent=parent,
            engine_id=engine_id,
            engine=search.Engine(
                display_name="Anuvadh policy search",
                data_store_ids=[store_id],
                solution_type=search.SolutionType.SOLUTION_TYPE_SEARCH,
                industry_vertical=search.IndustryVertical.GENERIC,
                search_engine_config=search.Engine.SearchEngineConfig(
                    search_tier=search.SearchTier.SEARCH_TIER_STANDARD,
                ),
            ),
        )
        operation.result(timeout=240)
        print("Created policy search app.", flush=True)

    fixture = Path(__file__).resolve().parents[1] / "data" / "policies.json"
    policies = json.loads(fixture.read_text(encoding="utf-8"))
    rows = []
    for policy in policies:
        fields = dict(policy)
        identifier = fields.pop("id")
        rows.append(search.Document(id=identifier, struct_data=fields))
    operation = documents.import_documents(request=search.ImportDocumentsRequest(
        parent=f"{store_name}/branches/default_branch",
        inline_source=search.ImportDocumentsRequest.InlineSource(documents=rows),
    ))
    result = operation.result(timeout=240)
    if result.error_samples:
        raise RuntimeError(str(result.error_samples))
    print(f"Imported {len(rows)} policy documents.", flush=True)
    print(f"{engine_name}/servingConfigs/default_search", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project")
    provision(parser.parse_args().project)
