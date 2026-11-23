"""Research lab: experiments on top of FairFare, not used by the app.

``env``         a slot simulator that generalises the research environment:
                requests may wait (patience), drivers may reposition, the
                dispatcher sees how long each request has waited. With no
                patience and no repositioning it is exactly the research replay.
``policies``    rider-aware dispatch scores, zone prices, repositioning movers.
``metrics``     rider and driver metrics from one run.
``experiments`` the experiment grids (E1-E5) and their reports.
"""
