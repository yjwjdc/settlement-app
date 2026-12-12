"""Pure settlement domain logic (no database, no HTTP).

Everything in this package works on plain values: integer won amounts, integer basis
point rates (1 bp = 0.01%) and ``YYYY-MM`` month strings. Floating point is never used.
"""
