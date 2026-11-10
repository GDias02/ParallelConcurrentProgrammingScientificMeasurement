package scientificmeasurement.mockserver

class MockHttpClientFactory {
    companion object {
        fun newClient(): MockHttpClient {
            val server = MockServer()
            val network = MockNetwork(server::handle)
            return MockHttpClient(network)
        }
    }
}