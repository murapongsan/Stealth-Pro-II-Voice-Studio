# SPDX-License-Identifier: GPL-3.0-only
"""Device transport armed only with a validated catalog plan."""
from scoped_probe_transport import ScopedProbeTransport
from resource_flash_transport import ResourceFlashTransport
from voice_catalog import BASE
class CatalogTransport(ResourceFlashTransport):
    def __init__(self,catalog,event=None):
        self.catalog=catalog;self.sectors=();self.permitted_pages={}
        self._active_sector_cache=None;self._rofs_unprotected_cache=False
        ScopedProbeTransport.__init__(self,event=event)
    def arm(self,plan,allow_directory=False):
        checked=self.catalog.between(plan.before,plan.after,plan.keys)
        if checked.sectors!=plan.sectors:raise ValueError('Altered plan sector list')
        if plan.touches_directory and not allow_directory:raise ValueError('Startup voice shares the ROFS directory sector; extra acknowledgement is required')
        self.sectors=plan.sectors
        self.permitted_pages={a:{plan.before[a-BASE:a-BASE+256],plan.after[a-BASE:a-BASE+256]} for s in plan.sectors for a in range(s,s+4096,256)}
