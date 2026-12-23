targetScope = 'resourceGroup'

param instanceName string
param customLocationId string
param profileName string = 'default'
param mqttEndpointName string = 'default'
param kafkaBootstrapServer string
param kafkaTopic string

@description('Enable only after reviewing the destination, identity, retention and broker persistence.')
param enableFlow bool = false

var locationRef = {
  name: customLocationId
  type: 'CustomLocation'
}

resource instance 'Microsoft.IoTOperations/instances@2026-07-01' existing = {
  name: instanceName
}

resource profile 'Microsoft.IoTOperations/instances/dataflowProfiles@2026-07-01' existing = {
  parent: instance
  name: profileName
}

resource destination 'Microsoft.IoTOperations/instances/dataflowEndpoints@2026-07-01' = {
  parent: instance
  name: 'airobot-eventstream'
  extendedLocation: locationRef
  properties: {
    endpointType: 'Kafka'
    kafkaSettings: {
      host: kafkaBootstrapServer
      authentication: {
        method: 'SystemAssignedManagedIdentity'
        systemAssignedManagedIdentitySettings: {}
      }
      tls: { mode: 'Enabled' }
    }
  }
}

resource forward 'Microsoft.IoTOperations/instances/dataflowProfiles/dataflows@2026-07-01' = {
  parent: profile
  name: 'airobot-windows'
  extendedLocation: locationRef
  properties: {
    mode: enableFlow ? 'Enabled' : 'Disabled'
    requestDiskPersistence: 'Enabled'
    operations: [
      {
        operationType: 'Source'
        sourceSettings: {
          endpointRef: mqttEndpointName
          dataSources: [ 'airobot/v1/+/windows' ]
        }
      }
      {
        operationType: 'Destination'
        destinationSettings: {
          endpointRef: last(split(destination.name, '/'))
          dataDestination: kafkaTopic
        }
      }
    ]
  }
}
