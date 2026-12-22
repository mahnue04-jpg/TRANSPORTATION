"""Isolated Creative Studio worker and controller.

This package does not render commercial video. It stores tenant-scoped jobs,
lets one worker poll outbound, and fails closed when commercial readiness
gates are not cleared.
"""
