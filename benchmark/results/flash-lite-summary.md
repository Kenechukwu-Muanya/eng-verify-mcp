# Flash-Lite native pilot

Model: gemini-3.5-flash-lite, free API tier, k=1, frozen 30 cases, native function calling.
Conditions: A no tools, B eng-verify tools, C isolated Python.

Preliminary scored finals: A 23/30, B 23/30, C 30/30.

A numeric slips included cases 4, 7, 12, 18, 19 and wrong conclusions on 27 and 29.
B corrected several A slips but hit tool-call limit with no final on cases 7, 8, 9, 12, 13, 19, 29.
C corrected all A slips in this pilot.

Caveat: B tool declarations used JSON-string maps for inputs/bounds/variables, causing argument friction and retries. This is harness/schema friction, not a clean MCP-native comparison yet. Do not launch Show HN on this alone.
