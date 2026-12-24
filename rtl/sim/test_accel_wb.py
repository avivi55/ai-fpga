import random
import cocotb
from cocotb.triggers import RisingEdge
from cocotb.clock import Clock

ADDR_CTRL    = 0  # 0x00
ADDR_STATUS  = 1  # 0x04
ADDR_DATA_A  = 2  # 0x08
ADDR_DATA_B  = 3  # 0x0C
ADDR_ACC_OUT = 4  # 0x10

def pack_four_i8_to_word(byte0, byte1, byte2, byte3):
    return (byte0 & 0xFF) | ((byte1 & 0xFF) << 8) | ((byte2 & 0xFF) << 16) | ((byte3 & 0xFF) << 24)

async def wb_write(dut, adr, data):
    dut.wb_adr_i.value = adr
    dut.wb_dat_i.value = data
    dut.wb_we_i.value  = 1
    dut.wb_sel_i.value = 0xF
    dut.wb_cyc_i.value = 1
    dut.wb_stb_i.value = 1

    await RisingEdge(dut.wb_clk_i)
    while dut.wb_ack_o.value == 0:
        await RisingEdge(dut.wb_clk_i)

    dut.wb_cyc_i.value = 0
    dut.wb_stb_i.value = 0
    dut.wb_we_i.value  = 0

async def wb_read(dut, adr):
    dut.wb_adr_i.value = adr
    dut.wb_we_i.value  = 0
    dut.wb_sel_i.value = 0xF
    dut.wb_cyc_i.value = 1
    dut.wb_stb_i.value = 1

    await RisingEdge(dut.wb_clk_i)
    while dut.wb_ack_o.value == 0:
        await RisingEdge(dut.wb_clk_i)

    val = int(dut.wb_dat_o.value)
    dut.wb_cyc_i.value = 0
    dut.wb_stb_i.value = 0
    return val

async def reset_dut(dut):
    dut.wb_rst_i.value = 1
    dut.wb_cyc_i.value = 0
    dut.wb_stb_i.value = 0
    dut.wb_we_i.value  = 0
    dut.wb_adr_i.value = 0
    dut.wb_dat_i.value = 0
    dut.wb_sel_i.value = 0

    await RisingEdge(dut.wb_clk_i)
    await RisingEdge(dut.wb_clk_i)
    dut.wb_rst_i.value = 0
    await RisingEdge(dut.wb_clk_i)
    dut._log.info("reset done")

@cocotb.test()
async def test_wishbone_basic_registers(dut):
    cocotb.start_soon(Clock(dut.wb_clk_i, 10, unit="ns").start())
    await reset_dut(dut)

    status = await wb_read(dut, ADDR_STATUS)
    acc    = await wb_read(dut, ADDR_ACC_OUT)
    assert status == 0
    assert acc == 0

    test_val_a = 0x12345678
    test_val_b = 0x87654321
    await wb_write(dut, ADDR_DATA_A, test_val_a)
    await wb_write(dut, ADDR_DATA_B, test_val_b)

    read_a = await wb_read(dut, ADDR_DATA_A)
    read_b = await wb_read(dut, ADDR_DATA_B)
    assert read_a == test_val_a, f"got: {hex(read_a)} | expected: {hex(test_val_a)}"
    assert read_b == test_val_b, f"got: {hex(read_b)} | expected: {hex(test_val_b)}"


@cocotb.test()
async def test_wishbone_dot_product_with_irq(dut):
    cocotb.start_soon(Clock(dut.wb_clk_i, 10, unit="ns").start())
    await reset_dut(dut)

    a_vec = [10, 20, 30, 40]
    b_vec = [1, 2, 3, 4]
    expected = sum(a * b for a, b in zip(a_vec, b_vec))

    await wb_write(dut, ADDR_DATA_A, pack_four_i8_to_word(*a_vec))
    await wb_write(dut, ADDR_DATA_B, pack_four_i8_to_word(*b_vec))

    # Bit 0 = START_PIO, Bit 1 = CLR_ACC, Bit 2 = IRQ_EN
    await wb_write(dut, ADDR_CTRL, 0x07)

    done = 0
    for _ in range(10):
        status = await wb_read(dut, ADDR_STATUS)
        done = (status >> 1) & 0x1
        if done:
            break
        await RisingEdge(dut.wb_clk_i)

    assert done == 1
    assert dut.irq_o.value == 1

    raw_acc = await wb_read(dut, ADDR_ACC_OUT)
    hw_acc = raw_acc if raw_acc < (1 << 31) else raw_acc - (1 << 32)
    assert hw_acc == expected

    await wb_write(dut, ADDR_STATUS, 0x04)
    await RisingEdge(dut.wb_clk_i)
    assert dut.irq_o.value == 0


@cocotb.test()
async def test_wishbone_pio_vector_dot_product(dut):
    cocotb.start_soon(Clock(dut.wb_clk_i, 10, unit="ns").start())
    await reset_dut(dut)

    num_words = 64
    a_elements = [random.randint(-50, 50) for _ in range(num_words * 4)]
    b_elements = [random.randint(-50, 50) for _ in range(num_words * 4)]
    expected_acc = sum(a * b for a, b in zip(a_elements, b_elements))

    for word_index in range(num_words):
        word_a = pack_four_i8_to_word(*a_elements[word_index * 4 : (word_index + 1) * 4])
        word_b = pack_four_i8_to_word(*b_elements[word_index * 4 : (word_index + 1) * 4])
        await wb_write(dut, ADDR_DATA_A, word_a)
        await wb_write(dut, ADDR_DATA_B, word_b)
        await wb_write(dut, ADDR_CTRL, 0x03 if word_index == 0 else 0x01)

    for _ in range(10):
        status = await wb_read(dut, ADDR_STATUS)
        if (status & 0x01) == 0:
            break
        await RisingEdge(dut.wb_clk_i)

    raw_acc = await wb_read(dut, ADDR_ACC_OUT)
    hw_acc = raw_acc if raw_acc < (1 << 31) else raw_acc - (1 << 32)

    dut._log.info(f"got: {hw_acc} | expected: {expected_acc}")
    assert hw_acc == expected_acc
