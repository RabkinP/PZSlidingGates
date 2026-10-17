require "SG_Gate"
require "SG_GateRemote"
require "SG_GateRemoteAccess"
require "Vehicles/ISUI/ISVehicleMenu"
require "ISUI/ISUIHandler"

local function addRemote(character)
    -- Use the same pairing, inventory, floor and range rules as the hotkey.
    -- Busy/unpowered gates remain selectable so activation explains the failure.
    if not SGGateRemote.nearest(character) then return end
    local menu = getPlayerRadialMenu(character:getPlayerNum())
    menu:addSlice(getText("ContextMenu_SG_UseRemote"), getTexture("media/textures/SG_RadialRemote.png"),
        SGGateRemote.activate, character)
    return true
end

-- Vanilla's keyboard dispatcher only opens the vehicle wheel if a car is
-- nearby. Allow a matching remote to open it on foot as well.
local remoteOnlyMenu
local originalKeyStart = ISUIHandler.onKeyStartPressed
ISUIHandler.onKeyStartPressed = function(key)
    local core = getCore()
    if core:isKey(KeybindId.VEHICLE_RADIAL_MENU, key) and not core:isDoingTextEntry() and not isGamePaused() then
        local character = getSpecificPlayer(0)
        if character and not character:isDead() and not ISVehicleMenu.getVehicleToInteractWith(character)
            and SGGateRemote.nearest(character) then
            ISVehicleMenu.showRadialMenu(character)
            local menu = getPlayerRadialMenu(character:getPlayerNum())
            remoteOnlyMenu = menu
            return
        end
    end
    return originalKeyStart(key)
end

local originalKeyReleased = ISUIHandler.onKeyPressed
ISUIHandler.onKeyPressed = function(key)
    local core = getCore()
    if remoteOnlyMenu and core:isKey(KeybindId.VEHICLE_RADIAL_MENU, key) then
        if not core:getOptionRadialMenuKeyToggle() then
            remoteOnlyMenu:undisplay()
        end
        remoteOnlyMenu = nil
        return
    end
    return originalKeyReleased(key)
end

local originalShowRadialMenuOutside = ISVehicleMenu.showRadialMenuOutside
function ISVehicleMenu.showRadialMenuOutside(character)
    if isGamePaused() then return end
    local playerNum = character:getPlayerNum()
    local menu = getPlayerRadialMenu(playerNum)
    local wasVisible = menu:isReallyVisible()
    originalShowRadialMenuOutside(character)
    if character:getVehicle() or wasVisible or not addRemote(character) then return end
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

local originalShowRadialMenu = ISVehicleMenu.showRadialMenu
function ISVehicleMenu.showRadialMenu(character)
    local menu = getPlayerRadialMenu(character:getPlayerNum())
    local speedControls = UIManager.getSpeedControls()
    local openingInside = character:getVehicle() and not menu:isReallyVisible()
        and not isGamePaused() and not (speedControls and speedControls:getCurrentGameSpeed() == 0)
    originalShowRadialMenu(character)
    -- AddUI can defer visibility until the next UI update. Decide whether this
    -- call opens the interior wheel from its prior state, not its new visibility.
    if openingInside then addRemote(character) end
end
