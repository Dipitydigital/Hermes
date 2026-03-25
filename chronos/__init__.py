"""
Chronos — Timezone arbitrage module for Hermes trading bot.

AGGRESSIVE model targeting $500k/year withdrawable profit through:
- High Kelly fractions (50-75%)
- Large position sizes (30-80%)
- High trade volume (15-25/day)
- Milestone-based protection floors as failsafe

Exploits information asymmetries across global markets by monitoring
regional news sources hours before US market open.
"""

__version__ = "0.2.0"

# Lazy imports to avoid circular dependencies
# Use: from chronos.config import ChronosSettings
# Use: from chronos.portfolio.phase_config import Phase, PHASE_CONFIGS
