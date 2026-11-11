package scientificmeasurement.experiments

interface Experiment 
{
    /**
     * Returns the name of the experiment
     */
    fun getName(): String
    
    /**
     * Runs the code of the experiment using all of it's given params
     */
    fun run(params : ExperimentParams)
}