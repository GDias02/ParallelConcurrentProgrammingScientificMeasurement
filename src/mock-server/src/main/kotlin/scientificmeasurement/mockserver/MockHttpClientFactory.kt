package scientificmeasurement.mockserver

class MockHttpClientFactory (){
    
    public fun newClient(): MockHttpClient {
        val server = MockServer()
        val network = MockNetwork(server::handle)
        return MockHttpClient(network)
    }
}