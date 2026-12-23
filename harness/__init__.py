"""KiCad-agnostic wire-harness documentation engine.

Layers (dependencies point downward only):

    cli  ->  emit/*        (outputs: CSV wire list, WireViz YAML)
         ->  engine        (assembles the Harness model)
         ->  specs         (per-net harness metadata: gauge/color/length/cable/no)
         ->  ingest/*      (connectivity source: netlist file, or KiCad 11 live)
         ->  model         (pure data classes; no I/O, no KiCad knowledge)

The `ingest` package is the swap point: a netlist file, a schematic or a board,
the latter two read from KiCad 11 over its IPC API. The engine and everything
above it never change.
"""
__version__ = "0.1.0"
