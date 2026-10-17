require "SG_GateRemote"
require "SG_GateRemoteUseAction"
require "ISUI/ISInventoryPaneContextMenu"
require "TimedActions/ISTimedActionQueue"
require "TimedActions/ISInventoryTransferAction"

local borrowed = {}

local function containers(character)
    -- Use vanilla's visible inventory/loot list, including its locked-container
    -- filter. Nested external bags must themselves be exposed in that list.
    return ISInventoryPaneContextMenu.getContainers(character)
end

local function accessible(character, container)
    local list = containers(character)
    return list and list:contains(container)
end

function SGGateRemote.availableItems(character)
    local result, seen = SGGateRemote.items(character), {}
    for _, item in ipairs(result) do seen[item:getID()] = true end
    local list = character and containers(character)
    if not list then return result end
    for i = 0, list:size() - 1 do
        local items = list:get(i):getItems()
        for j = 0, items:size() - 1 do
            local item = items:get(j)
            if item:getFullType() == SGGateRemote.itemType and not seen[item:getID()] then
                seen[item:getID()] = true
                result[#result + 1] = item
            end
        end
    end
    return result
end

local nearest = SGGateRemote.nearest
function SGGateRemote.nearest(character, selectedItem)
    return nearest(character, selectedItem, SGGateRemote.availableItems(character))
end

local function returnAction(transaction)
    local character, item, source = transaction.character, transaction.item, transaction.source
    local action = ISInventoryTransferAction:new(character, item, character:getInventory(), source)
    -- Native transfers merge compatible queued actions. Keep this return after
    -- the button press, even if an earlier action targets the same container.
    action:setOnComplete(function() end)
    local valid = action.isValid
    function action:isValid()
        return accessible(character, source) and valid(self)
    end
    return action
end

local activate = SGGateRemote.activate
function SGGateRemote.activate(character, selectedItem)
    if not character or character:isDead() or borrowed[character] then return false end
    local id, item = SGGateRemote.nearest(character, selectedItem)
    if not item or SGGateRemote.owned(character, item:getID()) then
        return activate(character, selectedItem)
    end
    local source = item:getContainer()
    local leaf, drive = SGGate.findRole(id, "leaf"), SGGate.findRole(id, "drive")
    if not source or not accessible(character, source) or not leaf or not drive then
        SGGateRemote.message(character, "unavailable")
        return false
    end
    if not luautils.walkToContainer(source, character:getPlayerNum()) then return false end
    local transaction = { character = character, item = item, source = source }
    local pickup = ISInventoryTransferAction:new(character, item, source, character:getInventory())
    pickup:setOnComplete(function() end)
    local validPickup = pickup.isValid
    function pickup:isValid()
        return accessible(character, source) and validPickup(self)
    end
    local use = ISSlidingGateRemoteUse:new(character, id, leaf:getModData().sgInstance,
        item:getID(), drive:getModData().sgDriveIdentity)
    local putBack = returnAction(transaction)
    transaction.actions = { pickup, use, putBack }
    borrowed[character] = transaction
    for _, action in ipairs(transaction.actions) do ISTimedActionQueue.add(action) end
    return true
end

Events.OnPlayerUpdate.Add(function(character)
    local transaction = borrowed[character]
    if not transaction then return end
    local queue = ISTimedActionQueue.getTimedActionQueue(character).queue
    for _, queued in ipairs(queue) do
        for _, action in ipairs(transaction.actions) do
            if queued == action then return end
        end
    end
    -- A cancelled action clears the queue. Try returning an already picked-up
    -- remote once, provided its original container is still accessible.
    if not transaction.recovery and not character:isDead()
        and transaction.item:getContainer() == character:getInventory()
        and accessible(character, transaction.source) then
        transaction.recovery = true
        local action = returnAction(transaction)
        transaction.actions = { action }
        ISTimedActionQueue.add(action)
    else
        borrowed[character] = nil
    end
end)
