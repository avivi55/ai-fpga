library ieee;
use ieee.std_logic_1164.all;
use ieee.numeric_std.all;

entity accel_wishbone is
    port (
        wb_clk_i : in  std_logic;
        wb_rst_i : in  std_logic;
        wb_cyc_i : in  std_logic;
        wb_stb_i : in  std_logic;
        wb_we_i  : in  std_logic;
        wb_sel_i : in  std_logic_vector(3 downto 0);
        wb_adr_i : in  std_logic_vector(3 downto 0);
        wb_dat_i : in  std_logic_vector(31 downto 0);
        wb_dat_o : out std_logic_vector(31 downto 0);
        wb_ack_o : out std_logic;

        irq_o    : out std_logic
    );
end entity accel_wishbone;

architecture rtl of accel_wishbone is

    constant ADDRESS_REGISTER_CONTROL         : std_logic_vector(3 downto 0) := "0000"; -- 0 (0x00)
    constant ADDRESS_REGISTER_STATUS          : std_logic_vector(3 downto 0) := "0001"; -- 1 (0x04)
    constant ADDRESS_REGISTER_DATA_A          : std_logic_vector(3 downto 0) := "0010"; -- 2 (0x08)
    constant ADDRESS_REGISTER_DATA_B          : std_logic_vector(3 downto 0) := "0011"; -- 3 (0x0C)
    constant ADDRESS_REGISTER_ACCUMULATOR_OUT : std_logic_vector(3 downto 0) := "0100"; -- 4 (0x10)

    signal register_control_irq_enable         : std_logic := '0';
    signal register_data_operand_a             : std_logic_vector(31 downto 0) := (others => '0');
    signal register_data_operand_b             : std_logic_vector(31 downto 0) := (others => '0');

    signal pulse_start_programmed_io           : std_logic := '0';
    signal pulse_clear_accumulator             : std_logic := '0';
    signal flag_done_programmed_io             : std_logic := '0';
    signal interrupt_request_internal_register : std_logic := '0';

    signal mac_reset_active_low                : std_logic;
    signal mac_valid_output_signal             : std_logic;
    signal mac_accumulator_output_signal       : signed(31 downto 0);

    signal busy_counter_programmed_io          : unsigned(1 downto 0) := (others => '0');
    signal is_busy_programmed_io               : std_logic;

begin

    mac_reset_active_low  <= not wb_rst_i;
    irq_o                 <= interrupt_request_internal_register and register_control_irq_enable;
    is_busy_programmed_io <= '1' when (busy_counter_programmed_io /= 0 or pulse_start_programmed_io = '1') else '0';

    instance_vector_mac_unit : entity work.vec_mac_unit
        generic map (
            VECTOR_ELEMENT_COUNT  => 4,
            ELEMENT_BIT_WIDTH     => 8,
            ACCUMULATOR_BIT_WIDTH => 32
        )
        port map (
            clock               => wb_clk_i,
            reset_active_low    => mac_reset_active_low,
            enable              => '1',
            clear_accumulator   => pulse_clear_accumulator,
            valid_input         => pulse_start_programmed_io,
            vector_data_a_input => register_data_operand_a,
            vector_data_b_input => register_data_operand_b,
            valid_output        => mac_valid_output_signal,
            accumulator_output  => mac_accumulator_output_signal
        );

    process_wishbone_slave_bus_registers : process(wb_clk_i)
    begin
        if rising_edge(wb_clk_i) then
            if wb_rst_i = '1' then
                wb_ack_o                            <= '0';
                wb_dat_o                            <= (others => '0');
                register_control_irq_enable         <= '0';
                register_data_operand_a             <= (others => '0');
                register_data_operand_b             <= (others => '0');
                pulse_start_programmed_io           <= '0';
                pulse_clear_accumulator             <= '0';
                flag_done_programmed_io             <= '0';
                interrupt_request_internal_register <= '0';
                busy_counter_programmed_io          <= (others => '0');
            else
                wb_ack_o                  <= '0';
                pulse_start_programmed_io <= '0';
                pulse_clear_accumulator   <= '0';

                if mac_valid_output_signal = '1' then
                    flag_done_programmed_io             <= '1';
                    interrupt_request_internal_register <= '1';
                end if;

                if pulse_start_programmed_io = '1' then
                    busy_counter_programmed_io <= "11";
                elsif busy_counter_programmed_io /= 0 then
                    busy_counter_programmed_io <= busy_counter_programmed_io - 1;
                end if;

                if (wb_cyc_i = '1' and wb_stb_i = '1' and wb_ack_o = '0') then
                    wb_ack_o <= '1';

                    if wb_we_i = '1' then
                        case wb_adr_i is
                            when ADDRESS_REGISTER_CONTROL =>
                                pulse_start_programmed_io   <= wb_dat_i(0);
                                pulse_clear_accumulator     <= wb_dat_i(1);
                                register_control_irq_enable <= wb_dat_i(2);
                                if wb_dat_i(0) = '1' then
                                    flag_done_programmed_io <= '0';
                                end if;

                            when ADDRESS_REGISTER_DATA_A =>
                                register_data_operand_a <= wb_dat_i;

                            when ADDRESS_REGISTER_DATA_B =>
                                register_data_operand_b <= wb_dat_i;

                            when ADDRESS_REGISTER_STATUS =>
                                -- Write-1-to-Clear on interrupt flag
                                if wb_dat_i(2) = '1' then
                                    interrupt_request_internal_register <= '0';
                                end if;

                            when others =>
                                null;
                        end case;
                    else
                        case wb_adr_i is
                            when ADDRESS_REGISTER_CONTROL =>
                                wb_dat_o <= (2 => register_control_irq_enable, others => '0');

                            when ADDRESS_REGISTER_STATUS =>
                                wb_dat_o <= (
                                    0 => is_busy_programmed_io,
                                    1 => flag_done_programmed_io,
                                    2 => interrupt_request_internal_register,
                                    others => '0'
                                );

                            when ADDRESS_REGISTER_DATA_A =>
                                wb_dat_o <= register_data_operand_a;

                            when ADDRESS_REGISTER_DATA_B =>
                                wb_dat_o <= register_data_operand_b;

                            when ADDRESS_REGISTER_ACCUMULATOR_OUT =>
                                wb_dat_o <= std_logic_vector(mac_accumulator_output_signal);

                            when others =>
                                wb_dat_o <= (others => '0');
                        end case;
                    end if;
                end if;
            end if;
        end if;
    end process process_wishbone_slave_bus_registers;

end architecture rtl;
