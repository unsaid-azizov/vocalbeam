#!/usr/bin/env python3
"""
Extract owner names from Review Highlights using pattern matching
"""

import pandas as pd
import re

# Read the cold calling list
df = pd.read_excel('cold_calling_list.xlsx')

print("Extracting names from review highlights...")

def extract_names_from_text(text):
    """Extract likely person names from review text"""
    if pd.isna(text) or not text:
        return ""

    text = str(text)

    # Common patterns for names in reviews
    patterns = [
        r'\b([A-Z][a-z]+)\s+(?:was|is|did|came|arrived|fixed|helped|installed|replaced|repaired)',
        r'(?:Thanks to|Thank)\s+([A-Z][a-z]+)',
        r'\b([A-Z][a-z]+)\s+(?:has done|managed to|did such)',
        r'(?:from|by)\s+([A-Z][a-z]+)(?:\s+(?:was|is))',
    ]

    found_names = set()

    for pattern in patterns:
        matches = re.findall(pattern, text)
        for match in matches:
            # Filter out common non-names
            if match.lower() not in ['the', 'this', 'that', 'with', 'from', 'great', 'very', 'such', 'been', 'they', 'their', 'them', 'then']:
                if len(match) > 2:  # Must be at least 3 characters
                    found_names.add(match)

    return ", ".join(sorted(found_names)) if found_names else ""

# Extract names
extracted_count = 0
for idx, row in df.iterrows():
    if row['Owner/Contact Name'] == '[TO FIND]':
        highlights = row['Review Highlights']
        names = extract_names_from_text(highlights)

        if names:
            df.at[idx, 'Owner/Contact Name'] = names
            print(f"✅ {row['Business Name']}: {names}")
            extracted_count += 1
        else:
            print(f"⚠️  {row['Business Name']}: No names found")

# Save updated file
df.to_excel('cold_calling_list.xlsx', index=False)

print(f"\n✅ Updated {extracted_count} businesses with owner names")
print(f"📁 Saved to: cold_calling_list.xlsx")
