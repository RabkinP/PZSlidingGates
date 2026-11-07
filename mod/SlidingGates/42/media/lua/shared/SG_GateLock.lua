-- Gate locks are owned by vanilla and lock mods; this mod only reads them.
-- A gate is locked while any of its opening carriers (leaf or slave) carries a vanilla
-- lock sign. Nothing is written, copied or stored, and no mod-specific field is known.
-- Pocket blockers exist only while the gate is open and are ignored.
-- Authority only (singleplayer or server); MP clients never load this file.
require "SG_GateCommon"

SGGateLock = SGGateLock or {}

local OPENING_ROLES = { leaf = true, slave = true }

local function call(obj, method)
    local fn = obj and obj[method]
    if type(fn) ~= "function" then return nil end
    local ok, value = pcall(fn, obj)
    if ok then return value end
end

-- Vanilla signs: engine key/padlock flags and modData.CustomLock, which vanilla
-- ISLockDoor and IsoDoor read and lock mods set alongside the engine flag.
function SGGateLock.isDoorLocked(obj)
    if call(obj, "isLockedByKey") or call(obj, "isLocked") or call(obj, "isLockedByPadlock") then return true end
    return obj:getModData().CustomLock == true
end

function SGGateLock.isLocked(id)
    for _, obj in ipairs(SGGate.parts(id)) do
        if OPENING_ROLES[obj:getModData().sgRole] and SGGateLock.isDoorLocked(obj) then return true end
    end
    return false
end

function SGGateLock.notify(chr)
    chr = chr or getPlayer()
    if chr then chr:setHaloNote(getText(SGGate.refusalText("locked")), 255, 255, 255, 256) end
end
