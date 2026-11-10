package scientificmeasurement.mockserver

class MockHttpClientFactory {
    companion object {
        fun newClient(latency : Long): MockHttpClient {
            val server = MockServer()
            val network = MockNetwork(server::handle, latency)
            return MockHttpClient(network)
        }
    }
}