"""Structural generation schema; Pydantic retains the full validation contract."""
from app.schemas.llm_output import InterpretationOutput


def vertex_response_schema() -> dict:
    # Combined length/range/format constraints exceed Vertex's schema complexity
    # budget (400 INVALID_ARGUMENT). Keep the complete object structure, enums,
    # nullability and required fields on the wire, then validate every constraint
    # with InterpretationOutput after generation, including on the repair path.
    constraints = {
        'title', 'minLength', 'maxLength', 'pattern', 'format',
        'minimum', 'maximum', 'minItems', 'maxItems',
    }

    def simplify(node):
        if isinstance(node, list):
            return [simplify(value) for value in node]
        if not isinstance(node, dict):
            return node
        return {
            key: ({name: simplify(value) for name, value in item.items()}
                  if key in ('properties', '$defs') else simplify(item))
            for key, item in node.items() if key not in constraints
        }

    schema = simplify(InterpretationOutput.model_json_schema())
    # Historical offline fixtures may omit tasks, but new model calls must always
    # supply the array explicitly (possibly empty), as the SAD contract requires.
    schema['required'] = list(schema['properties'])
    return schema
