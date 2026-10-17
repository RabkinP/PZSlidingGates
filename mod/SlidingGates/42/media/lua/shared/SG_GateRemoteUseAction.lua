require "TimedActions/ISBaseTimedAction"
require "SG_GateRemote"

ISSlidingGateRemoteUse = ISBaseTimedAction:derive("ISSlidingGateRemoteUse")

function ISSlidingGateRemoteUse:isValid()
    return not self.character:isDead() and SGGateRemote.owned(self.character, self.remoteId) ~= nil
end
function ISSlidingGateRemoteUse:isValidStart() return self:isValid() end
function ISSlidingGateRemoteUse:start() end
function ISSlidingGateRemoteUse:update() end
function ISSlidingGateRemoteUse:perform() ISBaseTimedAction.perform(self) end
function ISSlidingGateRemoteUse:complete()
    if isClient() then return false end
    local state = SGGate.snapshot(self.gateId)
    local accepted, reason = SGGateRemote.handleRequest(self.character, {
        id = self.gateId, instance = self.instance, remoteId = self.remoteId,
        driveIdentity = self.driveIdentity, revision = state and state.revision,
        open = state and not state.open,
    })
    if isServer() then
        sendServerCommand(self.character, "SlidingGates", "result", {
            id = self.gateId, remote = true, accepted = accepted, reason = reason,
        })
    elseif not accepted then
        SGGateRemote.message(self.character, reason)
    end
    -- The button press is complete even if power/range changed. Continue to
    -- the queued return transfer instead of stranding the borrowed remote.
    return true
end
function ISSlidingGateRemoteUse:getDuration() return 1 end
function ISSlidingGateRemoteUse:new(character, gateId, instance, remoteId, driveIdentity)
    local o = ISBaseTimedAction.new(self, character)
    o.gateId, o.instance, o.remoteId, o.driveIdentity = gateId, instance, remoteId, driveIdentity
    o.maxTime = o:getDuration()
    return o
end
