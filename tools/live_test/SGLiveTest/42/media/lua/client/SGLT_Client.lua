-- Pre-release harness (client side): auto-connect, then answer the server scenario's requests.
require "SG_GateCommon"
require "SG_GateToggleAction"

local function log(s) print("[SGLT CLIENT] " .. s) end

-- One connection attempt per Lua state. A second serverConnect after RakNet starts breaks the login.
local connecting = false
Events.OnMainMenuEnter.Add(function()
    if isIngameState() or connecting or isClient() then return end
    connecting = true
    log("connecting")
    serverConnect("admin", "sgintegration", "127.0.0.1", "127.0.0.1", "16361", "", "", false, true, 1, "")
end)

local readyAt, acked, lastReady = nil, false, 0
Events.OnGameStart.Add(function() readyAt = getTimestampMs() + 8000; log("WORLD STARTED") end)

local function answer(args, ok, detail)
    log((ok and "PASS " or "FAIL ") .. args.label .. (detail and (" (" .. detail .. ")") or ""))
    sendClientCommand(getPlayer(), "SGLT", "answer", { label = args.label, ok = ok and true or false, detail = detail })
end

-- What the client knows about a gate it cannot find: registry entry, parts() result, and every object
-- around the id that carries the gate's metadata (read without the hasModData guard).
local function diagnose(id)
    local e = SGGate.registry()[id]
    local reg = type(e) == "table" and string.format("w=%s o=%s d=%s", tostring(e.width), tostring(e.orientation), tostring(e.direction)) or tostring(e)
    local x, y, z = SGGate.parseId(id)
    local found = {}
    for dx = -8, 8 do
        for dy = -8, 8 do
            local sq = getCell():getGridSquare(x + dx, y + dy, z)
            if sq then
                local objs = sq:getObjects()
                for i = 0, objs:size() - 1 do
                    local o = objs:get(i)
                    local has = o:hasModData()
                    local md = o:getModData()
                    if md.sgGate == id then
                        found[#found + 1] = string.format("%s@%d,%d has=%s", tostring(md.sgRole), dx, dy, tostring(has))
                    end
                end
            end
        end
    end
    local n = 0
    for _ in ipairs(SGGate.parts(id)) do n = n + 1 end
    return string.format("registry[%s] parts()=%d tagged=%d [%s]", reg, n, #found, table.concat(found, " "))
end

-- Requests whose answer needs replicated state to arrive first: polled until ok or deadline.
local watches = {}
local function watch(args, test)
    watches[#watches + 1] = { args = args, test = test, deadline = getTimestampMs() + 12000 }
end

Events.OnServerCommand.Add(function(module, command, args)
    if module ~= "SGLT" then return end
    -- a malformed request must fail the check, not stop a debug client on a Lua error
    if (command == "rest" or command == "stage" or command == "state" or command == "queue") and type(args.id) ~= "string" then
        answer(args, false, "request without a gate id"); return
    end
    local player = getPlayer()
    if command == "ack" then
        acked = true
    elseif command == "goto" then
        log("teleport to " .. math.floor(args.x) .. "," .. math.floor(args.y))
        player:teleportTo(args.x, args.y, 0)
    elseif command == "toggle" then
        -- the mod's own versioned network request, as its client sends it
        sendClientCommand(player, "SlidingGates", "snapshot", { id = args.id })
        sendClientCommand(player, "SlidingGates", "toggle", { id = args.id, instance = args.instance,
            revision = args.revision, open = args.open, request = 9000 + args.revision })
    elseif command == "rest" then
        watch(args, function()
            local leaf = SGGate.findRole(args.id, "leaf")
            if not leaf then return false, "leaf not found on the client: " .. diagnose(args.id) end
            local md = leaf:getModData()
            local moving = SGGate.isMoving(args.id)
            return (md.sgOpen == true) == args.open and not moving, string.format("sgOpen=%s isMoving=%s IsOpen=%s sgMoving=%s",
                tostring(md.sgOpen), tostring(moving), tostring(leaf:IsOpen()), tostring(md.sgMoving))
        end)
    elseif command == "stage" or command == "state" then
        watch(args, function()
            local leaf = SGGate.findRole(args.id, "leaf")
            local md = leaf and leaf:getModData()
            if not md then return false, "leaf not loaded" end
            local ok = md.sgDamage == args.stage and md.sgVisualDamage == args.stage
            if args.open ~= nil then ok = ok and (md.sgOpen == true) == args.open end
            return ok, "damage " .. tostring(md.sgDamage) .. "/" .. tostring(md.sgVisualDamage) .. " open=" .. tostring(md.sgOpen)
        end)
    elseif command == "queue" then
        -- the real player path: the timed action a door click queues
        ISTimedActionQueue.add(ISSlidingGateToggle:new(player, args.id))
        local okRole, role = pcall(function() return player:getRole():getName() end)
        answer(args, true, "queued as " .. (okRole and tostring(role) or "?"))
    end
end)

Events.OnTick.Add(function()
    local player = getPlayer()
    if not player then return end
    local t = getTimestampMs()
    if readyAt and not acked and t > readyAt and t - lastReady > 3000 then
        lastReady = t
        player:setGodMod(true); player:setInvisible(true)
        sendClientCommand(player, "SGLT", "ready", {})
    end
    for i = #watches, 1, -1 do
        local w = watches[i]
        local ok, detail = w.test()
        if ok or t > w.deadline then
            table.remove(watches, i)
            answer(w.args, ok, detail)
        end
    end
end)
