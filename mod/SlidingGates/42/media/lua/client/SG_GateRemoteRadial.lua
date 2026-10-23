require "SG_Gate"
require "SG_GateRemote"
require "SG_GateRemoteAccess"
require "Vehicles/ISUI/ISVehicleMenu"
require "ISUI/ISUIHandler"

SGGateRemoteRadial = {}

-- Other mods (e.g. RV interiors) wrap the same vehicle wheel. Our additions
-- must never stop vanilla or their slices: always run the original first and
-- contain any error from our own code.
local function guarded(fn, ...)
    local ok, result = pcall(fn, ...)
    if not ok then print("SlidingGates: remote wheel error: " .. tostring(result)) return end
    return result
end

local function addRemote(character)
    -- Use the same pairing, inventory, floor and range rules as the hotkey.
    -- Busy/unpowered gates remain selectable so activation explains the failure.
    if not SGGateRemote.nearest(character) then return end
    local menu = getPlayerRadialMenu(character:getPlayerNum())
    menu:addSlice(getText("ContextMenu_SG_UseRemote"), getTexture("media/textures/SG_RadialRemote.png"),
        SGGateRemote.activate, character)
    return true
end

local function hasRemote(character)
    for _, item in ipairs(SGGateRemote.items(character)) do
        if not item:isBroken() then return true end
    end
end

-- Vanilla's keyboard dispatcher only opens the vehicle wheel if a car is
-- nearby. A separate listener opens it on foot for a matching remote; the
-- vanilla dispatcher itself is left registered and unchanged.
local remoteOnlyMenu
local function wantsRemoteOnly(key)
    local core = getCore()
    if not core:isKey(KeybindId.VEHICLE_RADIAL_MENU, key) or core:isDoingTextEntry() or isGamePaused() then return end
    local character = getSpecificPlayer(0)
    if not character or character:isDead() or character:getVehicle() then return end
    if ISVehicleMenu.getVehicleToInteractWith(character) then return end
    if AnimalContextMenu and core:isKey(KeybindId.ANIMAL_RADIAL_MENU, key)
        and AnimalContextMenu.getAnimalToInteractWith(character) then return end
    if not hasRemote(character) or not SGGateRemote.nearest(character) then return end
    return character
end

function SGGateRemoteRadial.onKeyStartPressed(key)
    local character = guarded(wantsRemoteOnly, key)
    if not character then return end
    ISVehicleMenu.showRadialMenu(character)
    remoteOnlyMenu = getPlayerRadialMenu(character:getPlayerNum())
end
Events.OnKeyStartPressed.Add(SGGateRemoteRadial.onKeyStartPressed)

-- On release vanilla would treat V without a car as Toggle UI. Only the
-- release of a wheel we opened is handled here; every other key goes to vanilla.
local originalKeyReleased = ISUIHandler.onKeyPressed
ISUIHandler.onKeyPressed = function(key)
    if remoteOnlyMenu and getCore():isKey(KeybindId.VEHICLE_RADIAL_MENU, key) then
        if not getCore():getOptionRadialMenuKeyToggle() then
            remoteOnlyMenu:undisplay()
        end
        remoteOnlyMenu = nil
        return
    end
    return originalKeyReleased(key)
end

local function finishOutside(character, menu, wasVisible)
    if isGamePaused() or character:getVehicle() or wasVisible or not addRemote(character) then return end
    local playerNum = character:getPlayerNum()
    -- Without a nearby car vanilla leaves an empty, hidden menu. The remote
    -- alone is enough to open the wheel, using vanilla positioning and controls.
    if not menu:isReallyVisible() then
        menu:setX(getPlayerScreenLeft(playerNum) + getPlayerScreenWidth(playerNum) / 2 - menu:getWidth() / 2)
        menu:setY(getPlayerScreenTop(playerNum) + getPlayerScreenHeight(playerNum) / 2 - menu:getHeight() / 2)
        menu:addToUIManager()
        getSoundManager():playUISound("UIVehicleMenuOpen")
        menu.sounds.undisplay = "UIVehicleMenuClose"
        if JoypadState.players[playerNum + 1] then
            menu:setHideWhenButtonReleased(Joypad.DPadUp)
            setJoypadFocus(playerNum, menu)
            character:setJoypadIgnoreAimUntilCentered(true)
        end
    end
end

local originalShowRadialMenuOutside = ISVehicleMenu.showRadialMenuOutside
function ISVehicleMenu.showRadialMenuOutside(character)
    local menu = getPlayerRadialMenu(character:getPlayerNum())
    local wasVisible = menu:isReallyVisible()
    originalShowRadialMenuOutside(character)
    guarded(finishOutside, character, menu, wasVisible)
end

local function openingInside(character)
    local menu = getPlayerRadialMenu(character:getPlayerNum())
    local speedControls = UIManager.getSpeedControls()
    return character:getVehicle() and not menu:isReallyVisible()
        and not isGamePaused() and not (speedControls and speedControls:getCurrentGameSpeed() == 0)
end

local originalShowRadialMenu = ISVehicleMenu.showRadialMenu
function ISVehicleMenu.showRadialMenu(character)
    -- AddUI can defer visibility until the next UI update. Decide whether this
    -- call opens the interior wheel from its prior state, not its new visibility.
    local opening = guarded(openingInside, character)
    originalShowRadialMenu(character)
    if opening then guarded(addRemote, character) end
end
