package scientificmeasurement.experiments

class ExperimentParams (
    val name : String,
    val latency : Int,
    val rps: Int,
    val timeInterval: Int,
    val seed: Int
){
    companion object {
        fun numOfExperimentParams() : Int{
            return 5
        }
    }
}