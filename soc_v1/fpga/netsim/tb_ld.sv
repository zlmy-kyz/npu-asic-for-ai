// serial command to the boot program: L 80002000, 3 bytes, CRC; then R of the same bytes
`timescale 1ps/1ps
module tb_ld;
  parameter int BIT = 16;
  logic clk = 0, tx, rx = 1; logic [3:0] btn = 4'b0001, led; logic [7:0] b; int got = 0;
  always #4000 clk = ~clk;
  fpga_top dut (.clk125(clk), .btn(btn), .sw(2'b00), .led(led), .uart_tx(tx), .uart_rx(rx));
  initial begin #1500000 btn = 0; end
  task automatic put(input logic [7:0] c);
    rx = 0; repeat (BIT) @(posedge dut.clk); for (int i = 0; i < 8; i++) begin rx = c[i]; repeat (BIT) @(posedge dut.clk); end rx = 1; repeat (BIT) @(posedge dut.clk);
  endtask
  initial begin
    wait (btn == 0); repeat (4) @(posedge dut.clk);
    forever begin @(negedge tx); repeat (BIT + BIT/2) @(posedge dut.clk); for (int i = 0; i < 8; i++) begin b[i] = tx; repeat (BIT) @(posedge dut.clk); end got++; $display("%0t got %02x", $time, b); end
  end
  initial begin
    wait (btn == 0); wait (got >= 10); repeat (2000) @(posedge dut.clk);       // "\r\nBOOT " and the id
    put("P"); wait (got >= 11);
    put("L"); put(8'h00); put(8'h20); put(8'h00); put(8'h80); put(3); put(0); put(0); put(0);
    put(8'h12); put(8'h34); put(8'h56); put(8'h3A); put(8'hA9); put(8'hC1); put(8'hD9);      // crc32, little end first
    wait (got >= 12); $display("answer to L: %02x (4b K, 45 E)", b);
    put("R"); put(8'h00); put(8'h20); put(8'h00); put(8'h80); put(3); put(0); put(0); put(0); wait (got >= 20); $display("END"); $finish;
  end
  initial begin repeat (400000) @(posedge clk); $display("TIMEOUT, got %0d", got); $finish; end
endmodule
