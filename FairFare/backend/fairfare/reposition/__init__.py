"""Driver repositioning: a second, separate decision layer next to the dispatcher.

The dispatcher (MOMAQL / FairFare, unchanged) decides which free driver gets a
ride. This package decides where a driver who is left free should wait:
stay, or drive empty to a nearby zone. ``core`` holds the RL formulation (state,
actions, reward, tabular Q-learning) and the two baselines; ``sim`` runs it in
the research slot environment; ``train`` and ``experiments`` are the command
lines; the live engine uses the same policies in continuous time.
"""
