<!-- Generated from tool.json by scripts/archive.py; do not edit. -->
# RDKit molecular descriptors

`chemistry.rdkit_descriptors` version 1.0.0 · MIT · tags: cheminformatics, rdkit, descriptors

> Molecular weight and logP for a list of SMILES strings, with RDKit.

Compute molecular weight and logP for a list of SMILES strings using RDKit. Invalid SMILES are reported, not dropped.

## Usage

Give a list of molecules as SMILES strings. The tool returns, per molecule, whether RDKit could parse it and, if so, its molecular weight (g/mol) and Crippen logP.

Use it to screen or annotate a set of molecules before heavier calculations. Invalid SMILES are kept in the result with `valid: false`, so the output lines up with the input.

## Example

Input:

```json
{
  "smiles": [
    "CCO",
    "c1ccccc1",
    "not-a-molecule"
  ]
}
```

Output:

```json
{
  "molecules": [
    {
      "smiles": "CCO",
      "valid": true,
      "molecular_weight": 46.069,
      "logp": -0.0014000000000000123
    },
    {
      "smiles": "c1ccccc1",
      "valid": true,
      "molecular_weight": 78.11399999999999,
      "logp": 1.6866
    },
    {
      "smiles": "not-a-molecule",
      "valid": false,
      "molecular_weight": null,
      "logp": null
    }
  ]
}
```

## Limitations

Only molecular weight and Crippen logP. Stereochemistry and charges are taken as written in the SMILES; nothing is standardised first.

## Arguments

```json
{
  "type": "object",
  "properties": {
    "smiles": {
      "type": "array",
      "items": {
        "type": "string"
      },
      "minItems": 1,
      "description": "Molecules as SMILES strings."
    }
  },
  "required": [
    "smiles"
  ]
}
```

## Result

```json
{
  "type": "object",
  "properties": {
    "molecules": {
      "type": "array",
      "items": {
        "type": "object",
        "properties": {
          "smiles": {
            "type": "string"
          },
          "valid": {
            "type": "boolean"
          },
          "molecular_weight": {
            "type": [
              "number",
              "null"
            ]
          },
          "logp": {
            "type": [
              "number",
              "null"
            ]
          }
        }
      }
    }
  }
}
```

## Runs as

- Runtime: ephemeral (rdkit==2024.3.5)
- Entrypoint: `main.py`
- Resources: 1 CPU, 2048 MB, 10 min

## Authors

- Jane Doe <jane.doe@example.org>
