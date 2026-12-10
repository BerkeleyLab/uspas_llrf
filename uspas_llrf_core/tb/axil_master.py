"""Register access by name over AXI4-Lite (cocotbext-axi), with the same
interface as model/local_bus.py's LocalbusAppMaster: write_reg, read_reg
(sign-extended as the map says), has_reg and reg_map."""
from cocotb.triggers import RisingEdge
from cocotbext.axi import AxiLiteBus, AxiLiteMaster, AxiResp

from ..model.local_bus import RegisterMap


class AxiLiteAppMaster:
    def __init__(self, entity, clock, reset, prefix='s_axi', regmap_json_path='llrf_shell.json'):
        self.reg_map = RegisterMap(regmap_json_path)
        self.clock, self.reset = clock, reset
        self.axi = AxiLiteMaster(AxiLiteBus.from_prefix(entity, prefix), clock, reset, reset_active_level=False)

    async def _out_of_reset(self):
        """AxiLiteMaster drops what is queued in reset: wait for aresetn."""
        if self.reset.value.is_resolvable and int(self.reset.value):
            return
        while not (self.reset.value.is_resolvable and int(self.reset.value)):
            await RisingEdge(self.reset)
        await RisingEdge(self.clock)

    def has_reg(self, reg_name):
        return getattr(self.reg_map, reg_name, None) is not None

    def _reg(self, reg_name, offset, access):
        reg = getattr(self.reg_map, reg_name, None)
        if reg is None:
            raise ValueError(f"Register {reg_name} not found in register map.")
        if reg.access not in ['rw', access]:
            raise ValueError(f"Register {reg_name} is not {'writable' if access == 'w' else 'readable'}.")
        if offset > 2**reg.addr_width - 1:
            raise IndexError(f"offset {offset} out of bounds for {reg_name}.")
        return reg

    async def write(self, addr, data):
        await self._out_of_reset()
        resp = await self.axi.write(addr * 4, (int(data) & 0xffff_ffff).to_bytes(4, 'little'))
        assert resp.resp == AxiResp.OKAY, f'write 0x{addr:05x}: {resp.resp}'

    async def read(self, addr):
        await self._out_of_reset()
        resp = await self.axi.read(addr * 4, 4)
        assert resp.resp == AxiResp.OKAY, f'read 0x{addr:05x}: {resp.resp}'
        return int.from_bytes(resp.data, 'little')

    async def write_reg(self, reg_name, data, offset=0):
        reg = self._reg(reg_name, offset, 'w')
        await self.write(reg.base_addr + offset, data)

    async def read_reg(self, reg_name, offset=0):
        reg = self._reg(reg_name, offset, 'r')
        v = await self.read(reg.base_addr + offset) & ((1 << reg.data_width) - 1)
        if reg.sign == 'signed' and v >> (reg.data_width - 1):
            v -= 1 << reg.data_width
        return v
