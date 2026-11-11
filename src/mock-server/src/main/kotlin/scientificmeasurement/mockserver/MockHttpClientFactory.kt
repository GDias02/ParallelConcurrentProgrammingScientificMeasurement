package scientificmeasurement.mockserver

import scientificmeasurement.mockserver.standard.MockHttpClient
import scientificmeasurement.mockserver.standard.MockNetwork
import scientificmeasurement.mockserver.standard.MockServer
import scientificmeasurement.mockserver.suspending.MockSuspendingHttpClient
import scientificmeasurement.mockserver.suspending.MockSuspendingNetwork
import scientificmeasurement.mockserver.suspending.MockSuspendingServer

class MockHttpClientFactory {
    companion object {
        fun newClient(latency: Long): MockHttpClient {
            val server = MockServer()
            val network = MockNetwork(
                server = server::handle,
                latency = latency
            )
            return MockHttpClient(network)
        }

        fun newSuspendingClient(latency: Long): MockSuspendingHttpClient {
            val server = MockSuspendingServer()
            val network = MockSuspendingNetwork(
                server = server::handle,
                latency = latency,
            )
            return MockSuspendingHttpClient(network)
        }
    }
}