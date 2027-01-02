"""Moving a company's people out of another HR system and into Relay.

Files are read (`tables`), their columns recognised (`columns`), every row checked (`plan`) and only
then saved (`save`). Checking never writes, so the Owner sees exactly what will happen first.
"""
