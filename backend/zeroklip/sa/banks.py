"""Universal branch codes for the main South African banks.

Used only to pre-fill the branch code field (the user can change it). Confirm a
code on the bank's own website before relying on it for payments.
"""

UNIVERSAL_BRANCH_CODES = {
    "Absa": "632005",
    "African Bank": "430000",
    "Bidvest Bank": "462005",
    "Capitec": "470010",
    "Discovery Bank": "679000",
    "FNB": "250655",
    "Investec": "580105",
    "Nedbank": "198765",
    "Standard Bank": "051001",
    "TymeBank": "678910",
}

BANK_ACCOUNT_TYPES = ("Current/Cheque", "Savings", "Transmission", "Credit card")
