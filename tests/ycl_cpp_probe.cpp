// Isolated local interoperability tool, no hardware or command authority.
#include "protocol.hpp"

#include <iostream>
#include <poll.h>
#include <unistd.h>
#include <string>

namespace ycl = yorik::ycl;
namespace wire = yorik::ycl::v1;

int main(int argc, char** argv) {
    try {
        if (argc < 3) throw std::invalid_argument("serve PATH COUNT GENERATION | probe PATH | reject PATH CODE");
        const std::string mode = argv[1];
        if (mode == "serve" && argc == 5) {
            std::size_t parsed{};
            const int count = std::stoi(argv[3], &parsed);
            const std::string generation = argv[4];
            if (parsed != std::string(argv[3]).size() || count < 1 || count > 64 ||
                !ycl::valid_id(generation)) throw std::invalid_argument("invalid test arguments");
            ycl::LocalRouter router(argv[2]);
            std::cout << "READY" << std::endl;
            for (int i = 0; i < count; ++i) {
                std::optional<ycl::RoutedMessage> request;
                try {
                    request = router.receive(5000);
                } catch (const ycl::Error& e) {
                    const std::string code = e.what();
                    if (code != "INVALID_FRAMING" && code != "INVALID_SIZE" && code != "INVALID_ROUTE")
                        throw;
                    std::cout << "DROPPED " << code << std::endl;
                    continue;
                }
                if (!request) throw ycl::Error("TEST_RECEIVE_TIMEOUT");
                std::string reply;
                try {
                    reply = ycl::respond_health(request->payload, generation);
                } catch (const ycl::Error& e) {
                    const std::string code = e.what();
                    if (code != "MALFORMED" && code != "MISSING_HEADER" && code != "INVALID_IDENTITY")
                        throw;
                    // Uncorrelatable input is dropped; no guessed reply identity.
                    std::cout << "DROPPED " << code << std::endl;
                    continue;
                }
                router.reply(*request, reply);
            }
            // The test controller acknowledges receipt of the final reply
            // via stdin before we close a LINGER=0 socket. Not a wire command.
            pollfd input{STDIN_FILENO, POLLIN, 0};
            char stop{};
            if (::poll(&input, 1, 5000) != 1 || !(input.revents & POLLIN) ||
                ::read(STDIN_FILENO, &stop, 1) != 1 || stop != 'q')
                throw ycl::Error("TEST_CONTROLLER_TIMEOUT");
            router.close();
            std::cout << "SERVER_COMPLETE" << std::endl;
        } else if (mode == "subscribe" && argc == 3) {
            ycl::LocalSubscriber subscriber(argv[2]);
            if (subscriber.receive(30)) throw ycl::Error("UNEXPECTED_PUBLICATION");
            std::cout << "SUBSCRIBER_READY" << std::endl;
            if (subscriber.receive(3000)!=std::optional<std::string>{"event"})
                throw ycl::Error("EXPECTED_PUBLICATION");
            subscriber.close();
            std::cout << "SUBSCRIBER_COMPLETE" << std::endl;
        } else if (mode == "probe" && argc == 3) {
            ycl::HealthClient client(argv[2]);
            const auto first = client.probe(3000);
            if (first.header().result() != wire::OK) throw ycl::Error("EXPECTED_OK");
            const auto generation = first.header().worker_generation();
            if (client.probe(3000, generation).header().result() != wire::OK)
                throw ycl::Error("EXPECTED_MATCH");
            auto stale = ycl::uuid4();
            if (stale == generation) throw ycl::Error("IDENTITY_COLLISION");
            if (client.probe(3000, stale).header().result() != wire::STALE_GENERATION)
                throw ycl::Error("EXPECTED_STALE_GENERATION");
            client.close();
            std::cout << "CLIENT_COMPLETE" << std::endl;
        } else if (mode == "reject" && argc == 4) {
            ycl::HealthClient client(argv[2]);
            try {
                client.probe(1000);
                throw std::logic_error("unexpected successful probe");
            } catch (const ycl::Error& e) {
                if (std::string(e.what()) != argv[3]) throw;
            }
            try {
                client.probe(1000);
                throw std::logic_error("unexpected socket reuse");
            } catch (const ycl::Error& e) {
                if (std::string(e.what()) != "CLOSED") throw;
            }
            client.close();
            std::cout << "CLIENT_RETIRED" << std::endl;
        } else {
            throw std::invalid_argument("invalid test arguments");
        }
        return 0;
    } catch (const std::exception& e) {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
