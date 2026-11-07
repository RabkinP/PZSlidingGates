-- Fallback motor source in tool loot, independent of appliance scrapping.
require "Items/ProceduralDistributions"

local MOTOR = "SlidingGates.ElectricMotor"
local WEIGHT = 0.8

for _, name in ipairs({ "GarageTools", "CrateTools" }) do
    local list = ProceduralDistributions.list[name]
    if list and list.items then
        table.insert(list.items, MOTOR)
        table.insert(list.items, WEIGHT)
    end
end
