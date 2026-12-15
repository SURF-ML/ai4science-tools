import json

from rdkit import Chem
from rdkit.Chem import Descriptors

with open("input.json") as f:
    args = json.load(f)

molecules = []
for smiles in args["smiles"]:
    mol = Chem.MolFromSmiles(smiles)
    molecules.append(
        {
            "smiles": smiles,
            "valid": mol is not None,
            "molecular_weight": Descriptors.MolWt(mol) if mol else None,
            "logp": Descriptors.MolLogP(mol) if mol else None,
        }
    )

with open("output.json", "w") as f:
    json.dump({"molecules": molecules}, f)
