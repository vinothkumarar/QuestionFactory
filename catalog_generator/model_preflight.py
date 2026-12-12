"""Credit-free OpenAI model access preflight for Question Factory.

GET /v1/models/{model} verifies the project's model access without creating
any generated text. Generation and academic review must both be resolvable.
"""
import json
import os
import sys

DEFAULT_MODEL = "gpt-6.1-sol"
RETIRED_MODELS = {"gpt-5"}


def configured_models(environ=None):
    env = os.environ if environ is None else environ
    generation = (env.get("OPENAI_MODEL") or DEFAULT_MODEL).strip()
    reviewer = (env.get("REVIEW_MODEL") or generation).strip()
    if not generation or not reviewer:
        raise RuntimeError("OPENAI_MODEL and REVIEW_MODEL must not be blank")
    for model in (generation, reviewer):
        if model in RETIRED_MODELS:
            raise RuntimeError(
                "Question Factory model '" + model +
                "' is deprecated. Set OPENAI_MODEL and REVIEW_MODEL to an available API model."
            )
    return {"generation": generation, "review": reviewer}


def check_models(client, selection):
    unique_models = list(dict.fromkeys(selection.values()))
    for model in unique_models:
        try:
            data = client.models.retrieve(model)
        except Exception as exc:
            # Do not expose credentials or entire response bodies in logs.
            raise RuntimeError(
                "OpenAI model access preflight failed for '" + model +
                "'. Generation has NOT started. Verify project model access and "
                "OPENAI_MODEL/REVIEW_MODEL configuration. Error type: " +
                type(exc).__name__
            ) from None
        if getattr(data, "id", None) != model:
            raise RuntimeError(
                "Model preflight returned a different model ID for '" + model + "'"
            )
    return unique_models


def main():
    from openai import OpenAI
    selection = configured_models()
    if not os.environ.get("OPENAI_API_KEY"):
        raise RuntimeError("OPENAI_API_KEY is missing")
    client = OpenAI(api_key=os.environ["OPENAI_API_KEY"], max_retries=0, timeout=20)
    verified = check_models(client, selection)
    print(json.dumps({
        "model_preflight": "passed",
        "generation_model": selection["generation"],
        "review_model": selection["review"],
        "verified_models": verified,
        "tokens_generated": 0,
    }), flush=True)


if __name__ == "__main__":
    try:
        main()
    except RuntimeError as exc:
        print("MODEL PREFLIGHT FAILED: " + str(exc), file=sys.stderr, flush=True)
        sys.exit(1)
