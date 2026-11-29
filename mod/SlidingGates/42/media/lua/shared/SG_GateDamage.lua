-- Automatically loaded on SP/server. Clients receive the authoritative stage.
require "SG_GateCore"
if isClient() then return end

local nextCheck = 0
Events.OnTick.Add(function()
    local now = getTimestampMs()
    if now < nextCheck then return end
    nextCheck = now + 2000 -- stages are visual only (75/50/25% health); seconds of delay are invisible
    SGGate.eachLoaded(SGGate.updateDamage)
end)
