package scientificmeasurement.masterworkercoroutines

class MasterWorkerCoroutinesProject(
    private val latency : Long = 0L,
    private val reqPerSec : Int = 100
){
    private val concurrencyModel = "Master Worker"
    private val concurrencyPrimitive = "Coroutines"
    
    fun getName(): String = "$concurrencyModel - $concurrencyPrimitive"
    
    fun run() {


        
    }
} 