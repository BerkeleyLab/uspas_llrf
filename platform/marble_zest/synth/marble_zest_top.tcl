set outputDir ./_xilinx
# this script's directory, for the files beside it (cdc_waivers.tcl)
set script_dir [file dirname [file normalize [info script]]]
file mkdir $outputDir


# Read in dependencies file
set flist [lindex $argv 0]
puts "Obtaining dependencies from $flist"

# Read in FSET identifier
set fset [lindex $argv 1]
puts "Building for $fset"

# Read in defines such as frequency
set verilog_defines [lindex $argv 2]
puts "Obtaining $verilog_defines"

set clean_str [string map {"-D" ""} $verilog_defines]
set verilog_defines_list [regexp -all -inline {\S+} $clean_str]
set verilog_defines_list [linsert $verilog_defines_list 0 "REVC_1W"]
puts "verilog_defines_list: $verilog_defines_list"

# extract REFCLK_FREQ from verilog_defines
set match [lsearch -inline -glob $verilog_defines_list "EVR_GT_REF_FREQ_MHZ=*"]
set REFCLK_FREQ [lindex [split $match "="] 1]

# Marble
set part "xc7k160tffg676-2"
puts "Synthesizing for part $part"

create_project marble_zest_top_$fset $outputDir -part $part -force

if {[llength $argv] >= 5} {
    set gitid_tcl [lindex $argv 3]
    puts "Sourcing $gitid_tcl"
    source $gitid_tcl

    set gt_tcl [lindex $argv 4]
    puts "Sourcing $gt_tcl with REFCLK_FREQ=$REFCLK_FREQ"
    source $gt_tcl
}
# git context information
array set git_status [get_git_context]

# this old_commit value matches that in build_rom.py --placeholder_rev
set old_commit [string toupper "da39a3ee5e6b4b0d3255bfef95601890afd80709"]
set new_commit $git_status(full_id)
git_id_print $new_commit

# Read in sources
set fp [open $flist r]
set file_data [read -nonewline $fp]
set f_lines [split $file_data "\n"]
close $fp

set flist_work ""
set flist_lib ""
set include_dirs ""
# The list is top_rules.mk's merged source list (+incdir+<dir> lines, then
# sources; .sv files are read as SystemVerilog), then constraints and the
# firmware image. Filter out VHDL sources that need adding to libraries
foreach l $f_lines {
   if { [string match "+incdir+*" $l] } {
      lappend include_dirs [string range $l 8 end]
   } elseif { [string match "*-library*" $l] } {
      lappend flist_lib $l
   } elseif { $l ne "" } {
      lappend flist_work $l
   }
}

puts "Adding VHDL files to libraries"
foreach l $flist_lib {
   set cmd "read_vhdl $l"
   puts $cmd
   eval $cmd
}

puts "Adding all other sources"
puts $flist_work
add_files $flist_work

# `include search order, from the list: the design directory (designs/<design>/marble),
# then platform/marble_zest, then the blocks' directories
set_property include_dirs $include_dirs [current_fileset]
puts "Include dirs: $include_dirs"

# Set design-top
set_property  top "marble_zest_top" [current_fileset]
set gitid_for_filename $git_status(short_id)$git_status(suffix)

set_property verilog_define $verilog_defines_list [current_fileset]
puts "DEFINES:"
puts [get_property verilog_define [current_fileset]]

launch_runs synth_1 -verbose
wait_on_run synth_1
open_run synth_1
# Compress image
set_property BITSTREAM.GENERAL.COMPRESS  TRUE  [current_design]

set_property STEPS.PHYS_OPT_DESIGN.IS_ENABLED true [get_runs impl_1]
launch_runs impl_1 -to_step route_design -verbose
wait_on_run impl_1
puts "Implementation done!"

open_run impl_1

set UID 32'hFEED0001
set_property BITSTREAM.CONFIG.USERID $UID [current_design]
set_property BITSTREAM.CONFIG.USR_ACCESS NONE [current_design]

proc project_rpt {dest_dir} {
    # Generate implementation timing & power report
    report_power -file $dest_dir/imp_power.rpt
    report_datasheet -v -file $dest_dir/imp_datasheet.rpt
    # crossings safe by construction, waived with their reasons (plan 14e)
    source $::script_dir/cdc_waivers.tcl
    report_cdc -v -details -file $dest_dir/cdc_report.rpt
    report_timing_summary -delay_type min_max -report_unconstrained -check_timing_verbose -max_paths 10 -input_pins -file $dest_dir/imp_timing.rpt
    # http://xillybus.com/tutorials/vivado-timing-constraints-error
    if {! [string match -nocase {*timing constraints are met*} [report_timing_summary -no_header -no_detailed_paths -return_string]]} {
        puts "Timing constraints weren't met. Please check your design."
        exit 2
    }
}

# Report error on failed timing
set dest_dir "$outputDir/marble_zest_top_$fset.runs"
project_rpt $dest_dir

# See bedrock for explanation
swap_gitid $old_commit $new_commit 16 0
swap_gitid $old_commit $new_commit 8 0

# One bitgen: X.x.bit, with Vivado's header, and X.x.bin, the headerless image
# for the SPI flash (-bin_file). apply_bit_stamp_mod (bedrock) turns X.x.bit
# into X.bit, with the header's date set to the commit's on a clean tree, so
# that a rebuild of a commit gives the same file; the .bin has no header.
# X is the name top_rules.mk's BITSTREAM expects.
set bit_base marble_zest_top_$fset.$gitid_for_filename
write_bitstream -force -bin_file $bit_base.x.bit
file rename -force $bit_base.x.bin $bit_base.bin
apply_bit_stamp_mod $bit_base $git_status(dirty) $git_status(time)
