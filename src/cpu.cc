#include "cpu.h"

#include "INIReader.h"

#include <sys/stat.h>

#include <cctype>
#include <cmath>
#include <iostream>
#include <sstream>
#include <stdexcept>

namespace dramsim3 {

void RandomCPU::ClockTick() {
    // Create random CPU requests at full speed
    // this is useful to exploit the parallelism of a DRAM protocol
    // and is also immune to address mapping and scheduling policies
    memory_system_.ClockTick();
    if (get_next_) {
        last_addr_ = gen();
        last_write_ = (gen() % 3 == 0);
    }
    get_next_ = memory_system_.WillAcceptTransaction(last_addr_, last_write_);
    if (get_next_) {
        memory_system_.AddTransaction(last_addr_, last_write_);
    }
    clk_++;
    return;
}

void StreamCPU::ClockTick() {
    // stream-add, read 2 arrays, add them up to the third array
    // this is a very simple approximate but should be able to produce
    // enough buffer hits

    // moving on to next set of arrays
    memory_system_.ClockTick();
    if (offset_ >= array_size_ || clk_ == 0) {
        addr_a_ = gen();
        addr_b_ = gen();
        addr_c_ = gen();
        offset_ = 0;
    }

    if (!inserted_a_ &&
        memory_system_.WillAcceptTransaction(addr_a_ + offset_, false)) {
        memory_system_.AddTransaction(addr_a_ + offset_, false);
        inserted_a_ = true;
    }
    if (!inserted_b_ &&
        memory_system_.WillAcceptTransaction(addr_b_ + offset_, false)) {
        memory_system_.AddTransaction(addr_b_ + offset_, false);
        inserted_b_ = true;
    }
    if (!inserted_c_ &&
        memory_system_.WillAcceptTransaction(addr_c_ + offset_, true)) {
        memory_system_.AddTransaction(addr_c_ + offset_, true);
        inserted_c_ = true;
    }
    // moving on to next element
    if (inserted_a_ && inserted_b_ && inserted_c_) {
        offset_ += stride_;
        inserted_a_ = false;
        inserted_b_ = false;
        inserted_c_ = false;
    }
    clk_++;
    return;
}

nlohmann::json RandomCPU::InputSummary() const {
    nlohmann::json j;
    j["type"] = "random";
    return j;
}

nlohmann::json StreamCPU::InputSummary() const {
    nlohmann::json j;
    j["type"] = "stream";
    return j;
}

namespace {

std::string Trim(const std::string& s) {
    size_t b = s.find_first_not_of(" \t\r\n");
    if (b == std::string::npos) return "";
    size_t e = s.find_last_not_of(" \t\r\n");
    return s.substr(b, e - b + 1);
}

// Parses an unsigned integer that must use the whole token. Returns false on
// an empty token, a sign, a stray character or a value above 64 bits.
bool ParseUnsigned(const std::string& token, int base, uint64_t& value) {
    std::string digits = token;
    if (base == 16 && digits.size() > 2 && digits[0] == '0' &&
        (digits[1] == 'x' || digits[1] == 'X')) {
        digits = digits.substr(2);
    }
    if (digits.empty()) return false;
    for (char c : digits) {
        bool ok = base == 16 ? std::isxdigit(static_cast<unsigned char>(c))
                             : std::isdigit(static_cast<unsigned char>(c));
        if (!ok) return false;
    }
    try {
        size_t used = 0;
        value = std::stoull(digits, &used, base);
        return used == digits.size();
    } catch (const std::out_of_range&) {
        return false;  // above 64 bits
    }
}

std::string Upper(std::string s) {
    for (auto& c : s) {
        c = static_cast<char>(std::toupper(static_cast<unsigned char>(c)));
    }
    return s;
}

// Shows a byte that is not printable ASCII as \xHH (a tab as \t), so that a
// stray byte in the trace is visible in an error message.
std::string Escape(const std::string& s) {
    static const char kHex[] = "0123456789ABCDEF";
    std::string out;
    for (char ch : s) {
        unsigned char c = static_cast<unsigned char>(ch);
        if (c == '\t') {
            out += "\\t";
        } else if (c < 0x20 || c >= 0x7F) {
            out += "\\x";
            out += kHex[c >> 4];
            out += kHex[c & 0xF];
        } else {
            out += ch;
        }
    }
    return out;
}

// A pipe, FIFO or device can be read only once, so the check pass would use
// up the requests of the run.
bool IsRegularFile(const std::string& path) {
    struct stat info;
    return stat(path.c_str(), &info) == 0 && S_ISREG(info.st_mode);
}

}  // namespace

TraceReader::TraceReader(const std::string& file_name, int request_size_bytes,
                         uint64_t memory_bytes)
    : file_(file_name),
      file_name_(file_name),
      request_size_bytes_(request_size_bytes),
      memory_bytes_(memory_bytes) {
    if (!file_.is_open()) {
        std::cerr << "ERROR: cannot open trace file " << file_name << std::endl;
        std::exit(1);
    }
    struct stat info;
    if (stat(file_name.c_str(), &info) == 0 && S_ISDIR(info.st_mode)) {
        std::cerr << "ERROR: cannot open trace file " << file_name
                  << ": it is a directory" << std::endl;
        std::exit(1);
    }
}

void TraceReader::Error(const std::string& reason,
                        const std::string& line) const {
    std::cerr << file_name_ << ":" << line_no_ << ": error: " << Escape(reason);
    if (!line.empty()) std::cerr << ": \"" << Escape(line) << "\"";
    std::cerr << std::endl;
    std::exit(1);
}

bool TraceReader::Next(Transaction& trans) {
    std::string raw;
    // getline only fails at the end of the file or on an I/O error; format
    // errors are found below, line by line
    while (std::getline(file_, raw)) {
        line_no_++;
        // UTF-8 byte order mark written by some Windows editors
        if (line_no_ == 1 && raw.size() >= 3 &&
            raw.compare(0, 3, "\xEF\xBB\xBF") == 0) {
            raw.erase(0, 3);
        }
        std::string line = Trim(raw);
        if (line.empty() || line[0] == '#') {
            skipped_++;
            continue;
        }
        std::istringstream fields(line);
        std::string addr_s, op_s, cycle_s, extra;
        if (!(fields >> addr_s >> op_s >> cycle_s) || (fields >> extra)) {
            Error("expected '<hex address> <READ|WRITE> <cycle>'", line);
        }
        uint64_t addr = 0, cycle = 0;
        if (!ParseUnsigned(addr_s, 16, addr)) {
            Error("bad hexadecimal address '" + addr_s + "'", line);
        }
        std::string op = Upper(op_s);
        if (op != "READ" && op != "WRITE") {
            Error("unknown operation '" + op_s + "' (expected READ or WRITE)",
                  line);
        }
        if (!ParseUnsigned(cycle_s, 10, cycle)) {
            Error("bad decimal cycle '" + cycle_s + "'", line);
        }
        if (memory_bytes_ > 0 && addr >= memory_bytes_) {
            std::ostringstream msg;
            msg << "address 0x" << std::hex << addr << " is outside the "
                << std::dec << memory_bytes_ << "-byte memory of this config";
            Error(msg.str(), line);
        }
        if (valid_ > 0 && cycle < last_cycle_) {
            cycle_decrease_.Add(line_no_);
        }
        if (request_size_bytes_ > 0 &&
            addr % static_cast<uint64_t>(request_size_bytes_) != 0) {
            unaligned_.Add(line_no_);
        }
        last_cycle_ = cycle;
        valid_++;
        trans = Transaction(addr, op == "WRITE");
        trans.added_cycle = cycle;
        return true;
    }
    if (file_.bad()) {
        Error("I/O error while reading the trace", "");
    }
    return false;
}

TraceBasedCPU::TraceBasedCPU(const std::string& config_file,
                             const std::string& output_dir,
                             const std::string& trace_file, bool check_first)
    : CPU(config_file, output_dir),
      trace_name_(trace_file),
      checked_first_(check_first && IsRegularFile(trace_file)),
      reader_(trace_file, memory_system_.GetRequestSizeBytes(),
              memory_system_.GetMemorySizeBytes()) {
    {
        INIReader ini(config_file);
        long split = ini.GetInteger("other", "e2e_split_addr", 0);
        if (split < 0) {
            std::cerr << "e2e_split_addr must be >= 0" << std::endl;
            std::exit(1);
        }
        e2e_split_addr_ = static_cast<uint64_t>(split);
    }
    if (check_first && !checked_first_) {
        std::cerr << "NOTE: " << trace_file << " is not a regular file (pipe, "
                  << "FIFO or device), so it is read once and not checked "
                  << "before the run" << std::endl;
    }
    if (checked_first_) {
        // A separate pass over the whole file, so that a bad line near the end
        // stops the run before hours of simulation instead of after.
        TraceReader check(trace_file, memory_system_.GetRequestSizeBytes(),
                          memory_system_.GetMemorySizeBytes());
        Transaction t;
        while (check.Next(t)) {
        }
        file_lines_ = check.lines();
        file_valid_ = check.valid();
        if (check.cycle_decrease().count > 0) {
            std::cerr << "WARNING: " << trace_file << ": "
                      << check.cycle_decrease().count
                      << " line(s) have a cycle earlier than the line before "
                         "(first at line "
                      << check.cycle_decrease().first_line
                      << "); they are issued as soon as they are read"
                      << std::endl;
        }
        if (check.unaligned().count > 0) {
            std::cerr << "WARNING: " << trace_file << ": "
                      << check.unaligned().count << " address(es) are not "
                      << memory_system_.GetRequestSizeBytes()
                      << "-byte aligned (first at line "
                      << check.unaligned().first_line
                      << "); requests to the same line are not merged"
                      << std::endl;
        }
    }
}

void TraceBasedCPU::ClockTick() {
    memory_system_.ClockTick();
    if (!trace_finished_) {
        if (get_next_) {
            if (reader_.Next(trans_)) {
                get_next_ = false;
            } else {
                trace_finished_ = true;
                finished_clk_ = clk_;
            }
        }
        if (!trace_finished_ && trans_.added_cycle <= clk_) {
            get_next_ = memory_system_.WillAcceptTransaction(trans_.addr,
                                                             trans_.is_write);
            if (get_next_) {
                // recorded before AddTransaction: a forwarded read may call
                // back within the same memory cycle on some systems
                accept_delay_[clk_ - trans_.added_cycle]++;
                if (!trans_.is_write) {
                    read_issue_cycles_[trans_.addr].push_back(
                        trans_.added_cycle);
                }
                memory_system_.AddTransaction(trans_.addr, trans_.is_write);
            }
        }
    }
    clk_++;
    return;
}

void TraceBasedCPU::ReadCallBack(uint64_t addr) {
    // reads of one address return in the order they were sent
    auto it = read_issue_cycles_.find(addr);
    if (it == read_issue_cycles_.end() || it->second.empty()) return;
    e2e_read_latency_[clk_ - it->second.front()]++;
    if (e2e_split_addr_ > 0) {
        if (addr < e2e_split_addr_) {
            e2e_below_[clk_ - it->second.front()]++;
            last_return_below_ = clk_;
        } else {
            e2e_above_[clk_ - it->second.front()]++;
            last_return_above_ = clk_;
        }
    }
    it->second.pop_front();
    if (it->second.empty()) read_issue_cycles_.erase(it);
}

namespace {

// count, average, nearest-rank p50/p95/p99 and max of a {value: count} map
nlohmann::json Distribution(const std::map<uint64_t, uint64_t>& histo) {
    uint64_t count = 0;
    double sum = 0.0;
    for (const auto& kv : histo) {
        count += kv.second;
        sum += static_cast<double>(kv.first) * kv.second;
    }
    nlohmann::json j;
    j["count"] = count;
    j["avg"] = count == 0 ? 0.0 : sum / count;
    for (const auto& p : {std::make_pair("p50", 0.50), std::make_pair("p95", 0.95),
                          std::make_pair("p99", 0.99), std::make_pair("max", 1.0)}) {
        uint64_t rank = static_cast<uint64_t>(std::ceil(p.second * count));
        if (rank < 1) rank = 1;
        uint64_t cumulative = 0, value = 0;
        for (const auto& kv : histo) {
            cumulative += kv.second;
            value = kv.first;
            if (cumulative >= rank) break;
        }
        j[p.first] = count == 0 ? 0 : value;
    }
    return j;
}

}  // namespace

nlohmann::json TraceBasedCPU::InputSummary() const {
    nlohmann::json j;
    j["type"] = "trace";
    j["file"] = trace_name_;
    j["checked_before_run"] = checked_first_;
    j["finished"] = trace_finished_;
    j["finished_at_cycle"] = finished_clk_;
    if (checked_first_) {
        j["file_lines"] = file_lines_;
        j["file_valid"] = file_valid_;
    }
    // lines read so far by the simulation pass
    j["lines"] = reader_.lines();
    j["valid"] = reader_.valid();
    j["skipped"] = reader_.skipped();
    j["cycle_decrease"] = {{"count", reader_.cycle_decrease().count},
                           {"first_line", reader_.cycle_decrease().first_line}};
    j["unaligned"] = {{"count", reader_.unaligned().count},
                      {"first_line", reader_.unaligned().first_line}};
    // memory cycles; reads that had not returned when the run stopped are
    // not counted in e2e_read_latency_cycles
    j["accept_delay_cycles"] = Distribution(accept_delay_);
    j["e2e_read_latency_cycles"] = Distribution(e2e_read_latency_);
    if (e2e_split_addr_ > 0) {
        j["e2e_split_addr"] = e2e_split_addr_;
        j["e2e_read_latency_cycles_below_split"] = Distribution(e2e_below_);
        j["e2e_read_latency_cycles_above_split"] = Distribution(e2e_above_);
        j["last_read_return_cycle_below_split"] = last_return_below_;
        j["last_read_return_cycle_above_split"] = last_return_above_;
    }
    return j;
}

}  // namespace dramsim3
