"""Gemini Enterprise (Discovery Engine) search adapter.

NOT TESTED in this build environment: it needs your Google Cloud project, a Gemini Enterprise app
with data stores (upload the files in data/docs), and credentials.

Set these env vars to switch search over from the local fallback:
  GOOGLE_CLOUD_PROJECT, GEMINI_ENTERPRISE_ENGINE_ID, GEMINI_ENTERPRISE_LOCATION (default: global)
"""
import os


def enterprise_search(query, source_type=None, k=4):
    from google.cloud import discoveryengine_v1 as de  # pip install google-cloud-discoveryengine

    project = os.environ["GOOGLE_CLOUD_PROJECT"]
    location = os.getenv("GEMINI_ENTERPRISE_LOCATION", "global")
    engine = os.environ["GEMINI_ENTERPRISE_ENGINE_ID"]
    client = de.SearchServiceClient()
    serving = (f"projects/{project}/locations/{location}/collections/default_collection/"
               f"engines/{engine}/servingConfigs/default_search")
    spec = de.SearchRequest.ContentSearchSpec(
        snippet_spec=de.SearchRequest.ContentSearchSpec.SnippetSpec(return_snippet=True),
        extractive_content_spec=de.SearchRequest.ContentSearchSpec.ExtractiveContentSpec(
            max_extractive_answer_count=1),
    )
    resp = client.search(request=de.SearchRequest(
        serving_config=serving, query=query, page_size=k, content_search_spec=spec))
    out = []
    for r in resp.results:
        d = dict(r.document.derived_struct_data or {})
        text = ""
        if d.get("extractive_answers"):
            text = d["extractive_answers"][0].get("content", "")
        elif d.get("snippets"):
            text = d["snippets"][0].get("snippet", "")
        meta = dict(r.document.struct_data or {})
        out.append(dict(
            doc_id=meta.get("id") or r.document.id, doc_title=d.get("title", r.document.id),
            type=meta.get("type", "document"), date=meta.get("date"),
            status=meta.get("status", "current"), section="", text=text,
        ))
    if source_type:
        out = [o for o in out if o["type"] == source_type] or out
    return out
