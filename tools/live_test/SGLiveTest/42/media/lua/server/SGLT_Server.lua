-- Pre-release in-game scenarios (authority side). tools/live_test/run.py selects the phase through
-- Zomboid/Lua/sglt_phase.txt and reads the "[SGLT SERVER]" lines of the server console.
--   A: core variants, loaded-only polling across a chunk unload, build the persistence fixture
--   B: (after a server restart) verify the fixture, then a non-admin player through the real queue
if not isServer() then return end
require "SG_GateCore"
require "SG_GatePower"

local function log(s) print("[SGLT SERVER] " .. s) end
local function check(ok, what) log((ok and "PASS " or "FAIL ") .. what); return ok end
local function now() return getTimestampMs() end

local function readFile(name)
    local r = getFileReader(name, false)
    if not r then return nil end
    local lines, line = {}, r:readLine()
    while line do lines[#lines + 1] = line; line = r:readLine() end
    r:close()
    return lines
end
local function writeFile(name, lines)
    local w = getFileWriter(name, true, false)
    for _, line in ipairs(lines) do w:write(line .. "\n") end
    w:close()
end

local PHASE = (readFile("sglt_phase.txt") or {})[1] or "none"
local player
local function send(command, args) sendServerCommand(player, "SGLT", command, args or {}) end

-- ---------------------------------------------------------------- helpers

local function parts(id)
    local n = 0
    for _ in ipairs(SGGate.parts(id)) do n = n + 1 end
    return n
end

local function collision(id, open, label)
    local entry = SGGate.registry()[id]
    local x, y, z = SGGate.parseId(id)
    local ok, slaves = true, 0
    for _, o in ipairs(SGGate.parts(id)) do
        if o:getModData().sgRole == "slave" then
            slaves = slaves + 1
            ok = ok and o:IsOpen() == open
        end
    end
    ok = ok and slaves == entry.width
    for k = 1, entry.width do
        local sq = SGGate.cellAt(x, y, z, k, entry.orientation, entry.direction)
        local near = SGGate.edgeNeighbour(sq, entry.orientation)
        ok = ok and sq:isBlockedTo(near) == not open
    end
    return check(ok, label .. ": doors and edge collision match open=" .. tostring(open))
end

-- A clear site within reach of the player; the first opening cell must be within maxDistance tiles.
local function findSite(typeId, orientation, direction, side, maxDistance)
    local px, py = math.floor(player:getX()), math.floor(player:getY())
    for r = 0, 14 do
        for dy = -r, r do
            for dx = -r, r do
                if math.max(math.abs(dx), math.abs(dy)) == r then
                    local sq = getCell():getGridSquare(px + dx, py + dy, 0)
                    if sq and SGGate.canBuild(sq, typeId, orientation, direction, side) then
                        local first = SGGate.cellAt(sq:getX(), sq:getY(), 0, 1, orientation, direction)
                        local d = math.sqrt((player:getX() - first:getX() - 0.5) ^ 2 + (player:getY() - first:getY() - 0.5) ^ 2)
                        if not maxDistance or d <= maxDistance then return sq end
                    end
                end
            end
        end
    end
end

local function build(typeId, orientation, direction, quality, side, maxDistance)
    local sq = findSite(typeId, orientation, direction, side, maxDistance)
    if not sq then return nil end
    return SGGate.build(sq, typeId, 8, orientation, direction, quality, side)
end

local function damage(id, ratio)
    local slave = SGGate.findRole(id, "slave")
    slave:setHealth(math.floor(slave:getMaxHealth() * ratio))
end

local function settled(id, open)
    local s = SGGate.snapshot(id)
    return s and s.open == open and not s.moving
end

-- ---------------------------------------------------------------- step runner
-- A scenario is a list of steps. A step is either { run = fn } (runs once) or
-- { untilTrue = fn, timeout = ms, fail = "what" } (polled every tick until it returns true).

local queue, current, stepStart = {}, nil, 0
local function add(steps) for _, s in ipairs(steps) do queue[#queue + 1] = s end end
local function wait(ms) return { untilTrue = function(t) return t >= ms end, timeout = ms + 1000 } end

local function tick()
    if not player then return end
    if not current then
        current = table.remove(queue, 1)
        if not current then return end
        stepStart = now()
    end
    local t = now() - stepStart
    if current.run then
        current.run()
        current = nil
    elseif current.untilTrue(t) then
        current = nil
    elseif t > (current.timeout or 30000) then
        check(false, current.fail or "step timed out")
        current = nil
    end
end
Events.OnTickEvenPaused.Add(function()
    local ok, err = pcall(tick)
    if not ok then log("FATAL " .. tostring(err)); queue, current = {}, nil end
end)

-- ---------------------------------------------------------------- client confirmations

local pendingClient = {}
-- Sends when the step runs (args may be a function evaluated then) and waits for the client's answer.
local function expectClient(command, args, label)
    local sent = false
    return { untilTrue = function()
        if not sent then
            sent = true
            pendingClient[label] = "waiting"
            local a = type(args) == "function" and args() or args
            a.label = label
            send(command, a)
        end
        return pendingClient[label] ~= "waiting"
    end, timeout = 20000, fail = "client answered: " .. label }
end

local function roleName(p)
    local ok, name = pcall(function() return p:getRole():getName() end)
    return ok and tostring(name) or "?"
end

-- ---------------------------------------------------------------- scenario: core variants

local CORE = {
    { "chainlink", "N", "forward", "low", "inner" },
    { "chainlink4", "W", "reverse", "medium", "outer" },
    { "chainlink6", "N", "forward", "high", "inner" },
    { "wood", "W", "forward", "high", "inner" },
    { "wood4", "N", "reverse", "low", "outer" },
    { "wood6", "W", "reverse", "medium", "outer" },
}

local function coreSteps(c)
    local label = table.concat(c, "/")
    local g = {}
    local function clientToggle(open)
        return {
            { run = function()
                local s = SGGate.snapshot(g.id)
                send("toggle", { id = g.id, instance = s.instance, revision = s.revision, open = open })
            end },
            { untilTrue = function() return settled(g.id, open) end, timeout = 20000,
                fail = label .. ": settles open=" .. tostring(open) .. " after a client request" },
            { run = function() check(settled(g.id, open), label .. ": settled open=" .. tostring(open)); collision(g.id, open, label) end },
            expectClient("rest", function() return { id = g.id, open = open } end, label .. " client sees open=" .. tostring(open)),
        }
    end
    local steps = {
        { run = function()
            g.id = build(c[1], c[2], c[3], c[4], c[5], 3)
            if not check(g.id ~= nil, label .. ": built") then return end
            local s = SGGate.snapshot(g.id)
            check(s.width == SGGateTypes[c[1]].width and not s.open and s.quality == c[4] and s.side == c[5],
                label .. ": initial snapshot")
            collision(g.id, false, label)
            local leaf = SGGate.findRole(g.id, "leaf")
            leaf:getModData().CustomLock = true
            local opened, why = SGGate.toggle(g.id, player)
            check(not opened and why == "locked" and not SGGate.snapshot(g.id).open, label .. ": locked gate refuses to open")
            leaf:getModData().CustomLock = nil
            local drive = SGGate.installDrive(g.id, {})
            check(drive ~= nil and drive:getContainer() ~= nil, label .. ": drive installs with a battery slot")
            check(SGGate.removeDrive(g.id) ~= nil, label .. ": empty drive removes")
        end },
        wait(1500),
    }
    for _, s in ipairs(clientToggle(true)) do steps[#steps + 1] = s end
    steps[#steps + 1] = wait(1500)
    for _, s in ipairs(clientToggle(false)) do steps[#steps + 1] = s end
    steps[#steps + 1] = { run = function()
        SGGate.remove(g.id)
        check(SGGate.registry()[g.id] == nil and parts(g.id) == 0, label .. ": removal leaves nothing")
    end }
    steps[#steps + 1] = wait(1000)
    return steps
end

-- ---------------------------------------------------------------- scenario: loaded-only polling

local FAKE = "5000,5000,0" -- saved registry entry in a chunk nobody loads
local calls, fakeLookups = {}, 0
local realUpdate, realParts = SGGate.updateDamage, SGGate.parts
SGGate.updateDamage = function(id) calls[id] = (calls[id] or 0) + 1; return realUpdate(id) end
SGGate.parts = function(id) if id == FAKE then fakeLookups = fakeLookups + 1 end; return realParts(id) end

local function stageOf(id)
    local leaf = SGGate.findRole(id, "leaf")
    return SGGate.registry()[id].damage, leaf and leaf:getModData().sgVisualDamage
end

local function pollSteps()
    local P = {}
    local function at(stage) return function() local d, v = stageOf(P.id); return d == stage and v == stage end end
    return {
        { run = function()
            P.home = { x = player:getX(), y = player:getY() }
            SGGate.registry()[FAKE] = { width = 2, orientation = "N", direction = "forward", side = "inner", quality = "high", damage = 0 }
            P.id = build("chainlink", "N", "forward", "high", "inner")
            check(P.id ~= nil, "poll: built")
            damage(P.id, 0.70)
        end },
        { untilTrue = at(1), timeout = 6000, fail = "poll: stage 1 within 6 s of damage" },
        { run = function() log("PASS poll: stage 1 on the server"); P.calls = calls[P.id] or 0 end },
        expectClient("stage", function() return { id = P.id, stage = 1 } end, "poll: client stage 1"),
        wait(5000),
        { run = function()
            check((calls[P.id] or 0) > P.calls, "poll: loaded gate is polled")
            send("goto", { x = P.home.x + 600, y = P.home.y })
        end },
        { untilTrue = function() return SGGate.findRole(P.id, "leaf") == nil end, timeout = 300000,
            fail = "poll: gate chunk unloads after the player leaves" },
        { run = function() log("PASS poll: gate chunk unloaded"); P.calls = calls[P.id] or 0 end },
        wait(15000),
        { run = function()
            check((calls[P.id] or 0) - P.calls <= 1, "poll: unloaded gate is not polled (" .. ((calls[P.id] or 0) - P.calls) .. " calls in 15 s)")
            send("goto", { x = P.home.x, y = P.home.y })
        end },
        { untilTrue = function() return SGGate.findRole(P.id, "leaf") ~= nil end, timeout = 120000,
            fail = "poll: gate reloads when the player returns" },
        { run = function()
            check(stageOf(P.id) == 1, "poll: damage stage survives unload/reload")
            P.calls = calls[P.id] or 0
        end },
        wait(5000),
        { run = function()
            check((calls[P.id] or 0) > P.calls, "poll: reloaded gate is polled again")
            damage(P.id, 0.45)
        end },
        { untilTrue = at(2), timeout = 6000, fail = "poll: stage 2 after reload" },
        { run = function() log("PASS poll: stage 2 after reload") end },
        { run = function()
            check(fakeLookups == 0, "poll: saved gate in a never-loaded chunk is never looked up (" .. fakeLookups .. ")")
            SGGate.registry()[FAKE] = nil
            SGGate.remove(P.id)
        end },
        wait(1000),
    }, P
end

-- ---------------------------------------------------------------- scenario: persistence fixture

local FIXTURE = {
    { name = "open-damaged", c = { "chainlink4", "N", "forward", "high", "inner" }, open = true, damage = 2 },
    { name = "locked-outer", c = { "wood", "W", "forward", "medium", "outer" }, lock = true },
    { name = "drive-battery", c = { "chainlink", "N", "reverse", "low", "inner" }, drive = true },
}

local function persistBuildSteps()
    local built = {}
    local steps = {}
    for _, f in ipairs(FIXTURE) do
        steps[#steps + 1] = { run = function()
            local id = build(f.c[1], f.c[2], f.c[3], f.c[4], f.c[5])
            if not check(id ~= nil, "persist: built " .. f.name) then return end
            built[f.name] = id
            if f.damage == 2 then damage(id, 0.45) end
            if f.lock then SGGate.findRole(id, "leaf"):getModData().CustomLock = true end
            if f.drive then
                local drive = SGGate.installDrive(id, {})
                local battery = instanceItem("Base.CarBattery1")
                drive:getContainer():AddItem(battery)
                check(SGGatePower.battery(drive) ~= nil, "persist: battery in drive " .. f.name)
            end
            if f.open then check(SGGate.toggle(id, player), "persist: opening " .. f.name) end
        end }
        steps[#steps + 1] = { untilTrue = function()
            local id = built[f.name]
            if not id then return true end
            local d = stageOf(id)
            return settled(id, f.open == true) and d == (f.damage or 0)
        end, timeout = 25000, fail = "persist: " .. f.name .. " settles" }
    end
    steps[#steps + 1] = { run = function()
        local lines = {}
        for _, f in ipairs(FIXTURE) do
            local id = built[f.name]
            if id then
                local e = SGGate.registry()[id]
                lines[#lines + 1] = table.concat({ f.name, id, tostring(e.instance), tostring(f.open == true),
                    tostring(f.damage or 0), tostring(f.lock == true), tostring(f.drive == true), tostring(parts(id)), f.c[1], f.c[5] }, "|")
            end
        end
        writeFile("sglt_persist.txt", lines)
        log("persist: fixture recorded (" .. #lines .. " gates)")
    end }
    return steps
end

local function split(line)
    local t = {}
    for v in string.gmatch(line, "[^|]+") do t[#t + 1] = v end
    return t
end

local function persistVerifySteps()
    local fixture = {}
    for _, line in ipairs(readFile("sglt_persist.txt") or {}) do
        local t = split(line)
        fixture[#fixture + 1] = { name = t[1], id = t[2], instance = tonumber(t[3]), open = t[4] == "true", damage = tonumber(t[5]),
            lock = t[6] == "true", drive = t[7] == "true", parts = tonumber(t[8]), typeId = t[9], side = t[10] }
    end
    local steps = {
        { run = function() check(#fixture == #FIXTURE, "restart: fixture file lists " .. #fixture .. " gates") end },
    }
    for _, f in ipairs(fixture) do
        local label = "restart " .. f.name
        steps[#steps + 1] = { untilTrue = function() return SGGate.findRole(f.id, "leaf") ~= nil end, timeout = 60000,
            fail = label .. ": gate loads after the restart" }
        steps[#steps + 1] = { run = function()
            local e = SGGate.registry()[f.id]
            check(e ~= nil and e.instance == f.instance, label .. ": registry entry and instance kept")
            check(parts(f.id) == f.parts, label .. ": all " .. f.parts .. " parts present (" .. parts(f.id) .. ")")
            local s = SGGate.snapshot(f.id)
            check(s.open == f.open and not s.moving and s.type == f.typeId and s.side == f.side, label .. ": open state, type and side kept")
            collision(f.id, f.open, label)
            local d, v = stageOf(f.id)
            check(d == f.damage and v == f.damage, label .. ": damage stage " .. f.damage .. " kept (" .. tostring(d) .. "/" .. tostring(v) .. ")")
            if f.lock then
                check(SGGate.findRole(f.id, "leaf"):getModData().CustomLock == true, label .. ": lock sign kept")
                local opened, why = SGGate.toggle(f.id, player)
                check(not opened and why == "locked", label .. ": still refuses to open")
            end
            if f.drive then
                local drive = SGGate.findRole(f.id, "drive")
                check(drive ~= nil and SGGatePower.battery(drive) ~= nil, label .. ": drive and battery kept")
            end
        end }
        steps[#steps + 1] = expectClient("state", { id = f.id, open = f.open, stage = f.damage }, label .. ": client sees saved state")
    end
    return steps, fixture
end

-- ---------------------------------------------------------------- scenario: non-admin player

local function nonAdminSteps(fixture)
    local target
    for _, f in ipairs(fixture) do if f.name == "drive-battery" then target = f end end
    if not target then return { { run = function() check(false, "non-admin: fixture gate missing") end } } end
    local x, y = SGGate.parseId(target.id)
    local function queued(open, label)
        return {
            expectClient("queue", { id = target.id }, label .. ": client queued the toggle action"),
            { untilTrue = function() return settled(target.id, open) end, timeout = 20000, fail = label },
            { run = function() check(true, label); collision(target.id, open, label) end },
            wait(1500),
        }
    end
    local steps = {
        { run = function() send("goto", { x = x + 0.5, y = y + 1.5 }) end },
        wait(4000),
        { run = function() log("NONADMIN READY") end }, -- run.py demotes the player through RCON here
        { untilTrue = function() local r = roleName(player):lower(); return r ~= "admin" and r ~= "?" end,
            timeout = 60000, fail = "non-admin: player is no longer admin after RCON setaccesslevel" },
        { run = function() log("PASS non-admin: player role is " .. roleName(player)) end },
    }
    for _, s in ipairs(queued(true, "non-admin: queued action opens the gate")) do steps[#steps + 1] = s end
    for _, s in ipairs(queued(false, "non-admin: queued action closes the gate")) do steps[#steps + 1] = s end
    steps[#steps + 1] = { run = function() SGGate.findRole(target.id, "leaf"):getModData().CustomLock = true end }
    steps[#steps + 1] = expectClient("queue", { id = target.id }, "non-admin: client queued a toggle on the locked gate")
    steps[#steps + 1] = wait(5000)
    steps[#steps + 1] = { run = function()
        check(settled(target.id, false), "non-admin: locked gate stays closed")
        log("NONADMIN DONE") -- run.py restores the admin role
    end }
    return steps
end

local function cleanupSteps(fixture)
    return { { run = function()
        for _, f in ipairs(fixture) do if SGGate.registry()[f.id] then SGGate.remove(f.id) end end
        log("cleanup: fixture removed")
    end } }
end

-- ---------------------------------------------------------------- phases

local function startPhase()
    log("phase " .. PHASE .. " starting for " .. player:getUsername())
    if PHASE == "A" then
        for _, c in ipairs(CORE) do add(coreSteps(c)) end
        add((pollSteps()))
        add(persistBuildSteps())
        add({ { run = function() log("PHASE A DONE") end } })
    elseif PHASE == "B" then
        local steps, fixture = persistVerifySteps()
        add(steps)
        add(nonAdminSteps(fixture))
        add(cleanupSteps(fixture))
        add({ { run = function() log("PHASE B DONE") end } })
    else
        log("no phase selected")
    end
end

Events.OnClientCommand.Add(function(module, command, p, args)
    if module ~= "SGLT" then return end
    if command == "ready" and not player then
        player = p
        p:setGodMod(true); p:setInvisible(true)
        send("ack")
        startPhase()
    elseif command == "answer" then
        pendingClient[args.label] = args.ok and "ok" or "fail"
        log((args.ok and "PASS " or "FAIL ") .. "client " .. args.label .. (args.detail and (" (" .. args.detail .. ")") or ""))
    end
end)
